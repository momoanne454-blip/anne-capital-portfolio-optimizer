"""Suivi des portefeuilles : valorisation, performances, dividendes, cible et rééquilibrage."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from acpo.core.config import Settings
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    DividendRepository,
    PortfolioRecord,
    PortfolioRepository,
    PriceRepository,
    SecurityRepository,
)
from acpo.portfolio.ledger import (
    History,
    LedgerState,
    Performance,
    Transaction,
    TxnKind,
    Valuation,
    history,
    performance,
    replay,
    valuation,
)
from acpo.portfolio.rebalance import RebalancePlan, rebalance_orders
from acpo.portfolio.simulation import RebalancePolicy, SimulationResult, simulate
from acpo.services.optimization_service import sector_label


@dataclass(frozen=True, slots=True)
class DividendDue:
    symbol: str
    ex_date: date
    pay_date: date
    quantity: float
    per_share: float
    amount: float
    basis: str                       # « net » ou « brut »
    recorded: bool
    source_id: str

    @property
    def note(self) -> str:
        return f"Dividende ex {self.ex_date.isoformat()} ({self.basis}, {self.source_id})"


@dataclass(slots=True)
class PortfolioSnapshot:
    record: PortfolioRecord
    transactions: list[Transaction]
    state: LedgerState
    valuation: Valuation
    history: History
    performance: Performance
    names: dict[str, str]
    sectors: dict[str, str]
    dividends: list[DividendDue]
    prices: dict[str, tuple[float, date]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def last_prices(db: Database, symbols: Sequence[str], as_of: date
                ) -> dict[str, tuple[float, date]]:
    out: dict[str, tuple[float, date]] = {}
    if not symbols:
        return out
    frame = PriceRepository(db).frame(list(symbols), end=as_of)
    for s in frame.columns:
        col = frame[s].dropna()
        if len(col):
            out[str(s)] = (float(col.iloc[-1]), pd.Timestamp(col.index[-1]).date())
    return out


def dividend_entitlements(db: Database, txns: Sequence[Transaction], as_of: date
                          ) -> list[DividendDue]:
    """Dividendes de la base auxquels les positions donnaient droit (titres détenus la
    veille de la date de détachement). Montant net si publié, sinon brut (signalé)."""
    symbols = {t.symbol for t in txns if t.symbol}
    if not symbols:
        return []
    start = min(t.txn_date for t in txns)
    notes = {(t.symbol, t.note) for t in txns if t.kind is TxnKind.DIVIDEND}
    out = []
    for d in DividendRepository(db).find(start=start, end=as_of):
        if d.symbol not in symbols:
            continue
        qty = replay(txns, until=d.ex_date - timedelta(days=1)).positions.get(d.symbol)
        if qty is None or qty.quantity <= 0:
            continue
        per = d.net_amount if d.net_amount is not None else d.gross_amount
        basis = "net" if d.net_amount is not None else "brut"
        note = f"Dividende ex {d.ex_date.isoformat()} ({basis}, {d.source_id})"
        out.append(DividendDue(d.symbol, d.ex_date, d.payment_date or d.ex_date, qty.quantity,
                               per, qty.quantity * per, basis, (d.symbol, note) in notes,
                               d.source_id))
    return out


def snapshot(db: Database, pid: int, as_of: date) -> PortfolioSnapshot:
    repo = PortfolioRepository(db)
    rec = repo.get(pid)
    txns = repo.transactions(pid)
    st = replay(txns)
    syms = sorted({t.symbol for t in txns if t.symbol} | set(rec.target or {}))
    px = last_prices(db, syms, as_of)
    val = valuation(st, px)
    frame = PriceRepository(db).frame(syms, end=as_of) if syms else pd.DataFrame()
    if not frame.empty:
        frame.index = pd.to_datetime(frame.index)
    hist = history(txns, frame, as_of)
    perf = performance(txns, hist)
    secs = {s.symbol: s for s in SecurityRepository(db).find(include_rejected=True)}
    warns = []
    if val.stale:
        warns.append("Aucun cours en base, ligne valorisée à son coût : "
                     + ", ".join(val.stale) + ".")
    old = [s for s, (_p, d) in px.items() if s in st.held() and (as_of - d).days > 10]
    if old:
        warns.append("Dernier cours de plus de 10 jours : " + ", ".join(old) + ".")
    divs = dividend_entitlements(db, txns, as_of) if txns else []
    missing = [d for d in divs if not d.recorded]
    if missing:
        warns.append(f"{len(missing)} dividende(s) de la base non enregistré(s) dans le journal.")
    return PortfolioSnapshot(rec, txns, st, val, hist, perf,
                             {s: secs[s].name if s in secs else s for s in syms},
                             {s: sector_label(secs.get(s)) for s in syms}, divs, px, warns)


def plan_rebalance(snap: PortfolioSnapshot, settings: Settings) -> RebalancePlan:
    if not snap.record.target:
        raise ACPOError("Aucune cible définie pour ce portefeuille.")
    rate = settings.costs.total_rate() if settings.costs.is_set else 0.0
    plan = rebalance_orders({s: p.quantity for s, p in snap.state.held().items()},
                            {s: p for s, (p, _d) in snap.prices.items()}, snap.state.cash,
                            snap.record.target, rate)
    if not settings.costs.is_set:
        plan.notes.append("Barème de coûts non renseigné : frais non estimés.")
    return plan


def simulate_contributions(db: Database, settings: Settings, target: dict[str, float],
                           initial: float, periodic: float, every_months: int,
                           threshold: float, start: date | None = None
                           ) -> tuple[list[SimulationResult], list[str]]:
    if not target:
        raise ACPOError("Définissez d'abord une cible (pondérations).")
    frame = PriceRepository(db).frame(list(target), start=start)
    frame.index = pd.to_datetime(frame.index)
    rate = settings.costs.total_rate() if settings.costs.is_set else 0.0
    notes = ["Achats fractionnaires au dernier cours de chaque date (simplification).",
             "Trésorerie non rémunérée ; dividendes inclus seulement si les cours sont ajustés."]
    if not settings.costs.is_set:
        notes.append("Barème de coûts non renseigné : simulation sans frais.")
    out = [simulate(frame, target, initial, periodic, every_months, pol, threshold, rate)
           for pol in RebalancePolicy]
    first = frame[list(target)].dropna(how="any").index[0]
    notes.insert(0, f"Période simulée : {first:%d/%m/%Y} → {frame.index[-1]:%d/%m/%Y}, dates "
                 "où tous les titres de la cible sont cotés.")
    return out, notes


MIN_RISK_OBS = 20  # rendements quotidiens minimum pour estimer volatilité et VaR


@dataclass(frozen=True)
class RiskSummary:
    """Risque réalisé du portefeuille, mesuré sur l'indice TWR quotidien (hors flux)."""

    observations: int
    periods_per_year: float | None
    volatility: float | None          # annualisée
    var95: float | None               # VaR historique 95 % sur une séance
    sharpe: float | None              # None si taux sans risque non documenté
    note: str


def risk_summary(snap: PortfolioSnapshot, settings: Settings) -> RiskSummary:
    from acpo.quant.descriptive import historical_var
    from acpo.quant.performance import sharpe_ratio

    twr = snap.history.twr.dropna()
    r = twr.pct_change().dropna()
    n = len(r)
    if n < MIN_RISK_OBS:
        return RiskSummary(n, None, None, None, None,
                           f"Historique trop court ({n} rendements quotidiens, "
                           f"minimum {MIN_RISK_OBS}) : volatilité et VaR non calculées.")
    years = (twr.index[-1] - twr.index[0]).days / 365.25
    ppy = n / years if years > 0 else None
    if ppy is None:
        return RiskSummary(n, None, None, None, None, "Période nulle.")
    std = float(r.std(ddof=1))
    vol = std * ppy ** 0.5
    var95 = historical_var(r, 0.95)
    sharpe: float | None = None
    note = (f"{n} rendements quotidiens de l'indice TWR (flux exclus), "
            f"{round(ppy)} périodes par an mesurées sur la période.")
    try:
        rf = settings.require_risk_free()
        s = sharpe_ratio(float(r.mean()), std, ppy, rf)
        sharpe = s if s == s else None
    except ACPOError:
        note += " Ratio de Sharpe non calculé : taux sans risque non documenté (Paramètres)."
    return RiskSummary(n, ppy, vol, var95, sharpe, note)


def sector_split(snap: PortfolioSnapshot) -> pd.Series:
    lines = snap.valuation.lines
    if lines.empty:
        return pd.Series(dtype=float)
    sec = pd.Series({s: snap.sectors.get(str(s), "Non classé") for s in lines.index})
    return lines["valeur"].groupby(sec).sum().sort_values(ascending=False)


def line_performance(snap: PortfolioSnapshot) -> pd.Series:
    """Plus-value latente en % du coût, par ligne (lignes sans cours exclues)."""
    lines = snap.valuation.lines
    if lines.empty:
        return pd.Series(dtype=float)
    ok = lines[(lines["cout"] > 0) & ~lines.index.isin(snap.valuation.stale)]
    return (ok["latente"] / ok["cout"]).sort_values(ascending=False)
