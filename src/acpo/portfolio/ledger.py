"""Journal des opérations d'un portefeuille et état qui en découle (cahier des charges §10).

Conventions :

* Coût moyen pondéré (PRU) : les frais d'achat s'ajoutent au coût ; à la vente, la
  plus-value réalisée = produit net de frais − quantité × PRU.
* Trésorerie : dépôts − retraits + ventes nettes − achats (frais inclus) + dividendes − frais.
  Ni position courte ni découvert : une opération qui les créerait est refusée.
* Valorisation au dernier cours connu à la date ; sans aucun cours, la ligne est valorisée
  à son coût et signalée.
* Performances, clairement séparées :
  - performance de marché = rendement pondéré par le temps (TWR), indépendant des
    versements : r_t = (V_t − F_t) / V_{t−1} − 1, flux F_t comptés en fin de journée ;
  - performance totale = (valeur − apports nets) / apports nets ;
  - effet des flux = écart entre le rendement pondéré par les capitaux (TRI annualisé,
    qui dépend du calendrier des versements) et le TWR annualisé.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

import numpy as np
import pandas as pd
from scipy.optimize import brentq

EPS = 1e-9


class TxnKind(StrEnum):
    DEPOSIT = "depot"
    WITHDRAWAL = "retrait"
    BUY = "achat"
    SELL = "vente"
    DIVIDEND = "dividende"
    FEE = "frais"

    @property
    def label(self) -> str:
        return {"depot": "Dépôt", "retrait": "Retrait", "achat": "Achat", "vente": "Vente",
                "dividende": "Dividende", "frais": "Frais"}[self.value]


class LedgerError(ValueError):
    """Opération incohérente avec l'état du portefeuille."""


@dataclass(frozen=True, slots=True)
class Transaction:
    txn_date: date
    kind: TxnKind
    symbol: str | None = None
    quantity: float | None = None
    price: float | None = None
    fees: float = 0.0
    amount: float | None = None
    note: str = ""
    txn_id: int | None = None

    def __post_init__(self) -> None:
        k = self.kind
        if self.fees < 0:
            raise LedgerError("Les frais ne peuvent pas être négatifs.")
        if k in (TxnKind.BUY, TxnKind.SELL):
            if not self.symbol:
                raise LedgerError(f"{k.label} : titre obligatoire.")
            if not self.quantity or self.quantity <= 0 or not self.price or self.price <= 0:
                raise LedgerError(f"{k.label} : quantité et cours doivent être positifs.")
        elif k is TxnKind.DIVIDEND:
            if not self.symbol or not self.amount or self.amount <= 0:
                raise LedgerError("Dividende : titre et montant positif obligatoires.")
        elif not self.amount or self.amount <= 0:
            raise LedgerError(f"{k.label} : montant positif obligatoire.")

    @property
    def cash_flow(self) -> float:
        """Variation de trésorerie du portefeuille."""
        k = self.kind
        if k is TxnKind.BUY:
            return -(self.quantity or 0) * (self.price or 0) - self.fees
        if k is TxnKind.SELL:
            return (self.quantity or 0) * (self.price or 0) - self.fees
        if k in (TxnKind.DEPOSIT, TxnKind.DIVIDEND):
            return float(self.amount or 0)
        return -float(self.amount or 0)                      # retrait, frais

    @property
    def external_flow(self) -> float:
        """Apport (+) ou retrait (−) de l'investisseur ; 0 pour les autres opérations."""
        if self.kind is TxnKind.DEPOSIT:
            return float(self.amount or 0)
        if self.kind is TxnKind.WITHDRAWAL:
            return -float(self.amount or 0)
        return 0.0


def ordered(txns: Iterable[Transaction]) -> list[Transaction]:
    return sorted(txns, key=lambda t: (t.txn_date, t.txn_id if t.txn_id is not None else 1e18))


@dataclass(slots=True)
class Position:
    symbol: str
    quantity: float = 0.0
    cost: float = 0.0                    # coût total (frais d'achat inclus)

    @property
    def avg_cost(self) -> float:
        return self.cost / self.quantity if self.quantity > EPS else 0.0


@dataclass(slots=True)
class LedgerState:
    as_of: date | None = None
    cash: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    deposits: float = 0.0
    withdrawals: float = 0.0
    realized: float = 0.0
    dividends: float = 0.0
    fees: float = 0.0                    # tous les frais (opérations et frais isolés)

    @property
    def net_contributions(self) -> float:
        return self.deposits - self.withdrawals

    def held(self) -> dict[str, Position]:
        return {s: p for s, p in self.positions.items() if p.quantity > EPS}


def replay(txns: Iterable[Transaction], until: date | None = None) -> LedgerState:
    """Rejoue le journal dans l'ordre chronologique ; lève ``LedgerError`` si une opération
    crée une position courte ou un découvert."""
    st = LedgerState()
    for t in ordered(txns):
        if until is not None and t.txn_date > until:
            break
        st.as_of = t.txn_date
        k = t.kind
        if k is TxnKind.BUY:
            assert t.symbol and t.quantity and t.price
            pos = st.positions.setdefault(t.symbol, Position(t.symbol))
            pos.quantity += t.quantity
            pos.cost += t.quantity * t.price + t.fees
        elif k is TxnKind.SELL:
            assert t.symbol and t.quantity and t.price
            pos = st.positions.get(t.symbol, Position(t.symbol))
            if t.quantity > pos.quantity + EPS:
                raise LedgerError(f"Vente de {t.quantity:g} {t.symbol} le {t.txn_date:%d/%m/%Y}"
                                  f" : seulement {pos.quantity:g} détenu(s).")
            basis = pos.avg_cost * t.quantity
            st.realized += t.quantity * t.price - t.fees - basis
            pos.cost -= basis
            pos.quantity -= t.quantity
            if pos.quantity <= EPS:
                pos.quantity, pos.cost = 0.0, 0.0
        elif k is TxnKind.DIVIDEND:
            st.dividends += float(t.amount or 0)
        elif k is TxnKind.DEPOSIT:
            st.deposits += float(t.amount or 0)
        elif k is TxnKind.WITHDRAWAL:
            st.withdrawals += float(t.amount or 0)
        st.fees += t.fees + (float(t.amount or 0) if k is TxnKind.FEE else 0.0)
        st.cash += t.cash_flow
        if st.cash < -0.5:                          # tolérance d'arrondi : 0,5 FCFA
            raise LedgerError(f"Trésorerie négative ({st.cash:,.0f} FCFA) après l'opération "
                              f"du {t.txn_date:%d/%m/%Y} ({k.label}) : enregistrez d'abord un "
                              "dépôt.".replace(",", " "))
    return st


def check_new(txns: Sequence[Transaction], new: Transaction) -> None:
    """Vérifie qu'une opération ajoutée garde le journal cohérent (lève sinon)."""
    replay([*txns, new])


@dataclass(slots=True)
class Valuation:
    lines: pd.DataFrame                  # par titre
    market_value: float                  # titres
    total: float                         # titres + trésorerie
    unrealized: float
    stale: list[str]                     # titres valorisés au coût (aucun cours)


def valuation(st: LedgerState, last_prices: dict[str, tuple[float, date]]) -> Valuation:
    rows = []
    stale = []
    for s, p in st.held().items():
        px = last_prices.get(s)
        if px is None:
            price, d, value = None, None, p.cost
            stale.append(s)
        else:
            price, d = px
            value = p.quantity * price
        rows.append({"symbole": s, "quantite": p.quantity, "pru": p.avg_cost, "cours": price,
                     "date_cours": d, "valeur": value, "cout": p.cost,
                     "latente": value - p.cost if px is not None else 0.0})
    lines = pd.DataFrame(rows, columns=["symbole", "quantite", "pru", "cours", "date_cours",
                                        "valeur", "cout", "latente"]).set_index("symbole")
    mv = float(lines["valeur"].sum()) if len(lines) else 0.0
    total = mv + st.cash
    if len(lines):
        lines["poids"] = lines["valeur"] / total if total > 0 else np.nan
    else:
        lines["poids"] = pd.Series(dtype=float)
    return Valuation(lines, mv, total, float(lines["latente"].sum()) if len(lines) else 0.0,
                     stale)


@dataclass(slots=True)
class History:
    value: pd.Series                     # valeur totale quotidienne
    contributions: pd.Series             # apports nets cumulés
    flows: pd.Series                     # flux externes du jour
    twr: pd.Series                       # indice de performance de marché (base 1)


def history(txns: Sequence[Transaction], prices: pd.DataFrame, end: date) -> History:
    """Valeur quotidienne (jours ouvrés) du premier mouvement à ``end``. Les cours sont
    reportés depuis la dernière cotation ; avant la première cotation, ligne au coût."""
    tx = ordered(txns)
    if not tx:
        empty = pd.Series(dtype=float)
        return History(empty, empty, empty, empty)
    days = pd.bdate_range(pd.Timestamp(tx[0].txn_date), pd.Timestamp(end))
    days = days.union(pd.DatetimeIndex(sorted({pd.Timestamp(t.txn_date) for t in tx})))
    px = prices.reindex(prices.index.union(days)).sort_index().ffill().reindex(days)
    qty: dict[str, float] = {}
    cost: dict[str, float] = {}
    cash = contrib = 0.0
    vals, contribs, flows = [], [], []
    arr = px.to_numpy(dtype=float)
    col = {str(c): j for j, c in enumerate(px.columns)}
    i = 0
    for row, d in enumerate(days):
        flow = 0.0
        while i < len(tx) and pd.Timestamp(tx[i].txn_date) <= d:
            t = tx[i]
            cash += t.cash_flow
            flow += t.external_flow
            if t.kind in (TxnKind.BUY, TxnKind.SELL) and t.symbol:
                q0 = qty.get(t.symbol, 0.0)
                if t.kind is TxnKind.BUY:
                    cost[t.symbol] = cost.get(t.symbol, 0.0) + (t.quantity or 0) * (t.price or 0)
                    qty[t.symbol] = q0 + (t.quantity or 0)
                else:
                    if q0 > EPS:
                        cost[t.symbol] = cost.get(t.symbol, 0.0) * (1 - (t.quantity or 0) / q0)
                    qty[t.symbol] = q0 - (t.quantity or 0)
            i += 1
        contrib += flow
        mv = 0.0
        for s, q in qty.items():
            if q <= EPS:
                continue
            p = arr[row, col[s]] if s in col else np.nan
            mv += q * float(p) if np.isfinite(p) else cost.get(s, 0.0)
        vals.append(mv + cash)
        contribs.append(contrib)
        flows.append(flow)
    v = pd.Series(vals, index=days)
    f = pd.Series(flows, index=days)
    prev = v.shift(1)
    r = ((v - f) / prev - 1).where(prev > EPS).fillna(0.0)
    return History(v, pd.Series(contribs, index=days), f, (1 + r).cumprod())


def xirr(flows: Sequence[tuple[date, float]]) -> float | None:
    """Taux de rendement interne annualisé (convention réel/365). Flux du point de vue de
    l'investisseur : apports négatifs, retraits et valeur finale positifs."""
    f = [(d, a) for d, a in flows if abs(a) > EPS]
    if len(f) < 2 or not (any(a < 0 for _, a in f) and any(a > 0 for _, a in f)):
        return None
    d0 = min(d for d, _ in f)
    t = np.array([(d - d0).days / 365.0 for d, _ in f])
    a = np.array([x for _, x in f])

    def npv(rate: float) -> float:
        return float((a / (1 + rate) ** t).sum())

    try:
        return float(brentq(npv, -0.9999, 100.0, maxiter=500))
    except ValueError:
        return None


@dataclass(slots=True)
class Performance:
    twr_total: float | None
    twr_annual: float | None
    irr_annual: float | None
    total_return: float | None           # (valeur − apports nets) / apports nets
    gain: float                          # valeur − apports nets
    flow_effect: float | None            # TRI − TWR annualisés
    days: int


def performance(txns: Sequence[Transaction], hist: History) -> Performance:
    if hist.value.empty:
        return Performance(None, None, None, None, 0.0, None, 0)
    v_end = float(hist.value.iloc[-1])
    contrib = float(hist.contributions.iloc[-1])
    days = int((hist.value.index[-1] - hist.value.index[0]).days)
    twr_total = float(hist.twr.iloc[-1] - 1)
    twr_ann = (float((1 + twr_total) ** (365.0 / days) - 1)
               if days >= 30 and twr_total > -1 else None)
    cf = [(t.txn_date, -t.external_flow) for t in txns if t.external_flow]
    cf.append((hist.value.index[-1].date(), v_end))
    irr = xirr(cf) if days >= 30 else None
    total = (v_end - contrib) / contrib if contrib > EPS else None
    effect = irr - twr_ann if irr is not None and twr_ann is not None else None
    return Performance(twr_total, twr_ann, irr, total, v_end - contrib, effect, days)
