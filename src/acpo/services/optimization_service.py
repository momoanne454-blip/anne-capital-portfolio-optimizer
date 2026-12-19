"""Optimisation à partir de la base : estimation, contraintes BRVM, résolution, allocation.

Étapes :

1. analyse quantitative (Phase 4) : rendements espérés = moyennes historiques
   annualisées, covariance par l'estimateur choisi (dates communes) ; une
   matrice singulière ou mal conditionnée est refusée ;
2. contraintes de liquidité BRVM (facultatives, paramètres saisis par
   l'utilisateur) :
   * exclusion des titres dont le taux de séances avec échanges est inférieur
     au seuil choisi ;
   * plafond de position : w_i ≤ taux de participation × valeur moyenne
     quotidienne échangée × jours de liquidation / capital ;
3. Black-Litterman le cas échéant (paramètres validés, sinon refus motivé) ;
4. résolution et vérification (``acpo.optim.engine``) ;
5. traduction en nombre d'actions au dernier cours utilisable, avec frais.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import date

import pandas as pd

from acpo.core.config import Settings
from acpo.core.enums import Frequency
from acpo.core.errors import ACPOError
from acpo.core.models import Security
from acpo.data.calendar import market_calendar
from acpo.data.liquidity import liquidity_metrics
from acpo.optim.allocation import DiscreteAllocation, discrete_allocation
from acpo.optim.black_litterman import BLParameters, BLPosterior, posterior
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method, OptimizationInput, optimize
from acpo.optim.result import OptimizationResult
from acpo.persistence.db import Database
from acpo.persistence.repositories import PriceRepository, SecurityRepository
from acpo.quant.covariance import CovarianceMethod
from acpo.services.analytics_service import AnalysisRequest, run_analysis


@dataclass(frozen=True, slots=True)
class LiquidityRule:
    participation_rate: float | None = None    # part de la valeur quotidienne échangée
    liquidation_days: float | None = None      # séances pour constituer/liquider la ligne
    min_trading_ratio: float | None = None     # part minimale de séances avec échanges

    @property
    def caps_enabled(self) -> bool:
        return self.participation_rate is not None and self.liquidation_days is not None


@dataclass(frozen=True, slots=True)
class OptimizationRequest:
    method: Method = Method.MIN_VARIANCE
    capital: float = 10_000_000.0
    constraints: PortfolioConstraints = field(default_factory=PortfolioConstraints)
    frequency: Frequency = Frequency.WEEKLY
    cov_method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF
    cvar_level: float = 0.95
    liquidity: LiquidityRule = field(default_factory=LiquidityRule)
    bl: BLParameters | None = None
    symbols: list[str] | None = None


@dataclass(slots=True)
class PreparedProblem:
    inp: OptimizationInput
    constraints: PortfolioConstraints
    names: dict[str, str]
    sector_labels: dict[str, str]
    last_prices: pd.Series
    excluded: dict[str, str]
    warnings: list[str]
    basis: list[str]                # hypothèses et données retenues (pour l'affichage)
    bl: BLPosterior | None = None


@dataclass(slots=True)
class OptimizationReport:
    request: OptimizationRequest
    result: OptimizationResult
    problem: PreparedProblem
    allocation: DiscreteAllocation | None
    allocation_error: str | None


def _num(df: pd.DataFrame, row: str, col: str) -> float | None:
    if row not in df.index or col not in df.columns:
        return None
    v = pd.to_numeric(df[col], errors="coerce").loc[row]
    return None if pd.isna(v) else float(v)


def _sector_label(sec: Security | None) -> str:
    return sec.sector.label if sec is not None and sec.sector is not None else "Non classé"


def latest_market_caps(db: Database, symbols: Sequence[str]) -> tuple[dict[str, float],
                                                                     date | None, str]:
    """Dernière capitalisation utilisable de chaque titre (table market_cap_obs)."""
    caps: dict[str, float] = {}
    dates: list[str] = []
    sources: set[str] = set()
    for s in symbols:
        row = db.conn.execute(
            "SELECT m.obs_date, m.market_cap, d.name FROM market_cap_obs m JOIN data_source d "
            "ON d.source_id = m.source_id WHERE m.symbol = ? AND m.market_cap IS NOT NULL AND "
            "m.status IN ('valide','corrige','estime') ORDER BY m.obs_date DESC LIMIT 1",
            (s,)).fetchone()
        if row:
            caps[s] = float(row[1])
            dates.append(str(row[0]))
            sources.add(str(row[2]))
    d = date.fromisoformat(min(dates)) if dates else None
    return caps, d, " ; ".join(sorted(sources))


def prepare(db: Database, settings: Settings, req: OptimizationRequest) -> PreparedProblem:
    out = run_analysis(db, settings, AnalysisRequest(symbols=req.symbols,
                                                     frequency=req.frequency,
                                                     benchmark=None,
                                                     cov_method=req.cov_method))
    est = out.covariance
    if est is None:
        raise ACPOError(f"Matrice de covariance non estimable : {out.covariance_error}")
    est.require_well_conditioned()
    excluded = dict(out.result.excluded)
    warnings = list(out.warnings) + list(est.warnings)
    syms = [str(s) for s in est.annual.index]
    # --- liquidité
    prices = PriceRepository(db)
    close = prices.frame(syms)
    caps: dict[str, float] = {}
    cap_reasons: dict[str, str] = {}
    liq = req.liquidity
    if liq.caps_enabled or liq.min_trading_ratio is not None:
        vol = prices.frame(syms, "volume")
        val = prices.frame(syms, "value_traded")
        val = val.where(val.notna(), close * vol)
        start = est.start
        cal = market_calendar(close.loc[start:])
        lm = liquidity_metrics(close.loc[start:], vol.loc[start:], val.loc[start:], cal)
        if liq.min_trading_ratio is not None:
            for s in list(syms):
                ratio = _num(lm, s, "taux_echange")
                if ratio is None:
                    warnings.append(f"{s} : volumes indisponibles, filtre de liquidité non "
                                    "appliqué.")
                elif ratio < liq.min_trading_ratio:
                    excluded[s] = (f"Échangé lors de {ratio:.0%} des séances (minimum "
                                   f"{liq.min_trading_ratio:.0%}).")
                    syms.remove(s)
        if liq.caps_enabled:
            assert liq.participation_rate is not None and liq.liquidation_days is not None
            for s in syms:
                adv = _num(lm, s, "valeur_moyenne")
                if adv is None:
                    warnings.append(f"{s} : valeur échangée indisponible, aucun plafond de "
                                    "liquidité.")
                    continue
                cap = liq.participation_rate * adv * liq.liquidation_days / req.capital
                caps[s] = cap
                cap_reasons[s] = (f"{liq.participation_rate:.0%} × {adv:,.0f} FCFA/séance × "
                                  f"{liq.liquidation_days:g} séances").replace(",", " ")
    if len(syms) < 2:
        raise ACPOError("Moins de deux titres éligibles après les filtres : optimisation "
                        "impossible.")
    mu = pd.Series({s: out.result.metrics[s].mean_annual for s in syms})
    cov = est.annual.loc[syms, syms]
    scen = out.result.returns[syms].dropna()
    secs = {x.symbol: x for x in SecurityRepository(db).find(include_rejected=True)}
    sector_labels = {s: _sector_label(secs.get(s)) for s in syms}
    names = {s: secs[s].name if s in secs else s for s in syms}
    rf = out.result.rf_annual
    ann = out.result.annualization.method
    kappa = f"{est.condition_number:.3g}".replace(".", ",")
    basis = [f"Rendements espérés : moyennes historiques annualisées ({ann}).",
             f"Covariance : {est.method.value}, {est.n_obs} dates communes du "
             f"{est.start:%d/%m/%Y} au {est.end:%d/%m/%Y}, κ = {kappa}.",
             f"Taux sans risque : {out.rf_source}." if out.rf_source
             else "Taux sans risque : non renseigné.",
             f"Capital : {req.capital:,.0f} FCFA.".replace(",", " ")]
    bl_post: BLPosterior | None = None
    if req.method is Method.BLACK_LITTERMAN:
        if req.bl is None:
            raise ACPOError("Paramètres Black-Litterman manquants.")
        problems = req.bl.validate(syms)
        if rf is None:
            problems.append("Taux sans risque requis.")
        if problems:
            raise ACPOError("Black-Litterman non lancé :\n• " + "\n• ".join(problems))
        assert rf is not None
        bl_post = posterior(cov, req.bl, rf)
        mu, cov = bl_post.mu, bl_post.cov
        basis[0] = ("Rendements espérés : a posteriori de Black-Litterman (équilibre de marché "
                    f"+ {len(req.bl.views)} vue(s)), τ = {req.bl.tau} ({req.bl.tau_source}), "
                    f"δ = {req.bl.risk_aversion} ({req.bl.risk_aversion_source}).")
    cons = replace(req.constraints, sectors=sector_labels, asset_caps=caps,
                   cap_reasons=cap_reasons)
    last = close[syms].ffill().iloc[-1] if not close.empty else pd.Series(dtype=float)
    inp = OptimizationInput(mu, cov, est.periods_per_year, rf, scen)
    return PreparedProblem(inp, cons, names, sector_labels, last, excluded, warnings, basis,
                           bl_post)


def run_optimization(db: Database, settings: Settings, req: OptimizationRequest
                     ) -> OptimizationReport:
    prob = prepare(db, settings, req)
    res = optimize(prob.inp, req.method, prob.constraints, cvar_level=req.cvar_level)
    alloc: DiscreteAllocation | None = None
    err: str | None = None
    if res.weights is not None:
        try:
            alloc = discrete_allocation(res.weights, prob.last_prices, req.capital,
                                        settings.costs if settings.costs.is_set else None)
        except ValueError as exc:
            err = str(exc)
    return OptimizationReport(req, res, prob, alloc, err)


COMPARABLE = (Method.MIN_VARIANCE, Method.MAX_SHARPE, Method.TARGET_RETURN, Method.MAX_RETURN,
              Method.MIN_CVAR)


def skipped_methods(req: OptimizationRequest, rf: float | None,
                    methods: Sequence[Method] = COMPARABLE) -> dict[Method, str]:
    """Méthodes non comparables faute de paramètre (et non parce qu'irréalisables)."""
    out: dict[Method, str] = {}
    for m in methods:
        if m is Method.TARGET_RETURN and req.constraints.target_return is None:
            out[m] = "rendement cible non renseigné"
        elif m is Method.MAX_RETURN and req.constraints.max_volatility is None:
            out[m] = "volatilité maximale non renseignée"
        elif m is Method.MAX_SHARPE and rf is None:
            out[m] = "taux sans risque non renseigné"
    return out


def compare_methods(db: Database, settings: Settings, req: OptimizationRequest,
                    methods: Sequence[Method] = COMPARABLE) -> tuple[list[OptimizationResult],
                                                                     PreparedProblem]:
    """Mêmes données et mêmes contraintes pour toutes les méthodes. Les méthodes dont un
    paramètre manque sont écartées (``PreparedProblem.warnings`` l'indique)."""
    prob = prepare(db, settings, replace(req, method=Method.MIN_VARIANCE))
    skipped = skipped_methods(req, prob.inp.rf, methods)
    for m, why in skipped.items():
        prob.warnings.append(f"« {m.value} » non comparée : {why}.")
    results = [optimize(prob.inp, m, prob.constraints, cvar_level=req.cvar_level)
               for m in methods if m not in skipped]
    return results, prob
