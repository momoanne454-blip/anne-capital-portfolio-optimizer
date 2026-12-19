"""Tableau de bord des risques et simulations d'un portefeuille donné (pondérations)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import pandas as pd

from acpo.core.config import Settings
from acpo.core.enums import Frequency
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.persistence.repositories import SecurityRepository
from acpo.quant.covariance import CovarianceMethod
from acpo.risk import stress as st
from acpo.risk.measures import RiskReport, liquidity_exposure, risk_report
from acpo.risk.montecarlo import MCConfig, MCResult, simulate
from acpo.services.analytics_service import AnalysisRequest, run_analysis
from acpo.services.liquidity_service import liquidity_table, lookup
from acpo.services.optimization_service import sector_label


@dataclass(frozen=True, slots=True)
class RiskRequest:
    weights: Mapping[str, float]
    capital: float = 10_000_000.0
    frequency: Frequency = Frequency.WEEKLY
    cov_method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF
    horizon: int = 4
    benchmark: str | None = "BRVM-C"
    # Liquidité (paramètres de l'utilisateur ; ``None`` : analyse non effectuée)
    participation: float | None = None
    max_liquidation_days: float | None = None
    min_trading_ratio: float | None = None
    # Scénarios hypothétiques définis par l'utilisateur
    uniform_shocks: Sequence[float] = ()
    market_shock: float | None = None
    sector_shocks: Mapping[str, float] = field(default_factory=dict)
    worst_windows: Sequence[int] = (1, 4, 13)


@dataclass(slots=True)
class RiskOutcome:
    request: RiskRequest
    report: RiskReport
    weights: pd.Series
    names: dict[str, str]
    sectors: dict[str, str]
    betas: dict[str, float | None]
    stresses: list[st.StressResult]
    correlation: pd.DataFrame
    liquidity: pd.DataFrame | None
    returns: pd.DataFrame
    warnings: list[str] = field(default_factory=list)


def _validate(weights: Mapping[str, float]) -> pd.Series:
    w = pd.Series({k: float(v) for k, v in weights.items() if abs(float(v)) > 1e-12})
    if w.empty:
        raise ACPOError("Portefeuille vide : saisissez au moins une pondération.")
    if abs(float(w.sum()) - 1.0) > 1e-4:
        raise ACPOError("La somme des pondérations vaut "
                        f"{w.sum() * 100:.2f} %".replace(".", ",") + " : elle doit être égale "
                        "à 100 % (utilisez « Normaliser »).")
    return w / float(w.sum())


def _context(db: Database, settings: Settings, req: RiskRequest, w: pd.Series
             ) -> tuple[pd.DataFrame, pd.DataFrame, float, dict[str, float | None], list[str]]:
    out = run_analysis(db, settings, AnalysisRequest(
        symbols=list(w.index), frequency=req.frequency, benchmark=req.benchmark,
        cov_method=req.cov_method))
    missing = [s for s in w.index if s not in out.result.metrics]
    if missing:
        detail = "; ".join(f"{s} : {out.result.excluded.get(s, 'données absentes')}"
                           for s in missing)
        raise ACPOError("Historique insuffisant pour : " + detail)
    if len(w) > 1 and out.covariance is None:
        raise ACPOError(f"Covariance non estimable : {out.covariance_error}")
    if len(w) > 1:
        assert out.covariance is not None
        cov = out.covariance.annual.loc[list(w.index), list(w.index)]
    else:
        s = str(w.index[0])
        cov = pd.DataFrame([[out.result.metrics[s].vol_annual ** 2]], index=[s], columns=[s])
    betas = {s: out.result.metrics[s].beta for s in w.index}
    return (out.result.returns, cov, out.result.annualization.periods_per_year, betas,
            list(out.warnings))


def run_risk(db: Database, settings: Settings, req: RiskRequest) -> RiskOutcome:
    w = _validate(req.weights)
    returns, cov, n_per, betas, warns = _context(db, settings, req, w)
    secs = {x.symbol: x for x in SecurityRepository(db).find(include_rejected=True)}
    sectors = {s: sector_label(secs.get(s)) for s in w.index}
    names = {s: secs[s].name if s in secs else s for s in w.index}
    rep = risk_report(w, returns, cov, n_per, sectors, horizon=req.horizon)
    stresses: list[st.StressResult] = [st.uniform_shock(w, x) for x in req.uniform_shocks]
    if req.market_shock is not None and req.benchmark:
        stresses.append(st.beta_shock(w, betas, req.market_shock, req.benchmark))
    for sec, x in req.sector_shocks.items():
        stresses.append(st.sector_shock(w, sectors, sec, x))
    for win in req.worst_windows:
        res = st.historical_worst(w, returns, win)
        if res is not None:
            stresses.append(res)
    corr = st.correlation_sensitivity(w, cov, n_per, float(rep.portfolio_returns.mean()))
    liq: pd.DataFrame | None = None
    if req.participation is not None and req.max_liquidation_days is not None:
        lt = liquidity_table(db, list(w.index), rep.start)
        adv = {s: v for s in w.index if (v := lookup(lt, s, "valeur_moyenne")) is not None}
        ratio = {s: v for s in w.index if (v := lookup(lt, s, "taux_echange")) is not None}
        liq = liquidity_exposure(w, req.capital, adv, ratio, participation=req.participation,
                                 max_days=req.max_liquidation_days,
                                 min_trading_ratio=req.min_trading_ratio)
        missing = [s for s in w.index if s not in adv]
        if missing:
            warns.append("Valeur échangée indisponible (délai de liquidation inconnu) : "
                         + ", ".join(missing) + ".")
    return RiskOutcome(req, rep, w, names, sectors, betas, stresses, corr, liq, returns, warns)


def run_montecarlo(db: Database, settings: Settings, weights: Mapping[str, float],
                   config: MCConfig, frequency: Frequency = Frequency.WEEKLY) -> MCResult:
    w = _validate(weights)
    req = RiskRequest(weights, frequency=frequency, benchmark=None)
    returns, _cov, _n, _b, _w = _context(db, settings, req, w)
    return simulate(w, returns, config)
