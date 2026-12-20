"""Analyse quantitative titre par titre (cahier des charges §5).

Point d'entrée : ``analyze_assets``. Chaque indicateur est calculé sur les
rendements **simples** à la fréquence choisie, uniquement à partir des cours
disponibles. Un titre dont l'historique est trop court ou trop lacunaire est
exclu, avec le motif ; il n'est jamais complété artificiellement.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from acpo.core.enums import Frequency, ReturnType
from acpo.data.frequency import resample_prices
from acpo.quant import descriptive as ds
from acpo.quant.performance import NO_RF, market_model, sharpe_ratio, sortino_ratio
from acpo.quant.returns import Annualization, annualization_for, compute_returns


@dataclass(frozen=True, slots=True)
class AssetMetrics:
    symbol: str
    n_obs: int
    start: pd.Timestamp
    end: pd.Timestamp
    mean: float                 # rendement moyen périodique
    mean_annual: float          # moyenne × N
    variance: float             # variance périodique
    std: float                  # écart-type périodique
    vol_annual: float           # écart-type × √N
    sharpe: float | None
    sortino: float | None
    beta: float | None
    alpha_annual: float | None
    alpha_pvalue: float | None
    r_squared: float | None
    max_drawdown: float
    var95: float
    var99: float
    cvar95: float
    cvar99: float
    skewness: float
    excess_kurtosis: float
    cumulative: float
    zero_return_share: float    # part des rendements nuls (cours inchangé / figé)


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    metrics: dict[str, AssetMetrics]
    excluded: dict[str, str]
    returns: pd.DataFrame
    frequency: Frequency
    annualization: Annualization
    rf_annual: float | None
    benchmark: str | None
    benchmark_returns: pd.Series | None
    notes: list[str] = field(default_factory=list)

    def table(self) -> pd.DataFrame:
        return pd.DataFrame([vars_of(m) for m in self.metrics.values()]).set_index("symbol")


def vars_of(m: AssetMetrics) -> dict[str, object]:
    return {f: getattr(m, f) for f in m.__dataclass_fields__}


def analyze_assets(prices: pd.DataFrame, frequency: Frequency = Frequency.WEEKLY, *,
                   rf_annual: float | None = None,
                   benchmark: pd.Series | None = None, benchmark_name: str | None = None,
                   min_obs: int = 52, max_missing_ratio: float = 0.20) -> AnalysisResult:
    """Indicateurs par titre.

    ``prices`` : cours journaliers (validés), colonnes = symboles. La fréquence
    hebdomadaire est conseillée à la BRVM : elle atténue l'effet des cours figés
    des titres peu échangés sur la volatilité et les corrélations.
    """
    prices = prices.sort_index()
    ann = annualization_for(frequency, prices)
    px = resample_prices(prices, frequency).prices
    rets = compute_returns(px, ReturnType.SIMPLE, frequency=frequency).data
    bench_r: pd.Series | None = None
    if benchmark is not None and not benchmark.dropna().empty:
        b = benchmark.sort_index().astype(float)
        bpx = resample_prices(b.to_frame("b"), frequency).prices
        bench_r = compute_returns(bpx, ReturnType.SIMPLE, frequency=frequency).data["b"]
    notes = [f"Annualisation : {ann.method}.",
             "Rendements simples R(t) = P(t)/P(t-1) − 1, sans report de cours manquants."]
    if rf_annual is None:
        notes.append(NO_RF + " (Sharpe, Sortino, alpha de Jensen)")
    else:
        notes.append(f"Taux sans risque annuel retenu : {rf_annual:.2%}.")
    if bench_r is None:
        notes.append("Aucun indice de référence disponible : bêta et alpha non calculés.")
    metrics: dict[str, AssetMetrics] = {}
    excluded: dict[str, str] = {}
    n_per = ann.periods_per_year
    for sym in rets.columns:
        r = rets[sym]
        first = px[sym].first_valid_index()
        if first is None:
            excluded[sym] = "Aucun cours disponible."
            continue
        tail = r.loc[first:]
        # Le rendement de la première date cotée n'existe pas (pas de cours précédent).
        window = tail.iloc[1:] if not tail.empty and pd.isna(tail.iloc[0]) else tail
        if window.empty:
            excluded[sym] = ("Une seule période de cotation disponible : aucun rendement "
                             "ne peut être calculé.")
            continue
        rr = window.dropna()
        n = len(rr)
        if n < min_obs:
            excluded[sym] = f"{n} rendements disponibles (minimum {min_obs})."
            continue
        miss = 1.0 - n / max(len(window), 1)
        if miss > max_missing_ratio:
            excluded[sym] = (f"{miss:.0%} de périodes sans rendement calculable "
                             f"(maximum {max_missing_ratio:.0%}).")
            continue
        mean, std = float(rr.mean()), float(rr.std(ddof=1))
        mm = market_model(rr, bench_r, n_per, rf_annual, min_obs) if bench_r is not None else None
        dd = ds.drawdown(rr)
        metrics[sym] = AssetMetrics(
            symbol=str(sym), n_obs=n, start=pd.Timestamp(rr.index[0]),
            end=pd.Timestamp(rr.index[-1]), mean=mean, mean_annual=mean * n_per,
            variance=std * std, std=std, vol_annual=std * np.sqrt(n_per),
            sharpe=None if rf_annual is None else sharpe_ratio(mean, std, n_per, rf_annual),
            sortino=None if rf_annual is None else sortino_ratio(rr, n_per, rf_annual),
            beta=mm.beta if mm else None, alpha_annual=mm.alpha_annual if mm else None,
            alpha_pvalue=mm.alpha_pvalue if mm else None,
            r_squared=mm.r_squared if mm else None,
            max_drawdown=dd.max_drawdown,
            var95=ds.historical_var(rr, 0.95), var99=ds.historical_var(rr, 0.99),
            cvar95=ds.historical_cvar(rr, 0.95), cvar99=ds.historical_cvar(rr, 0.99),
            skewness=ds.sample_skewness(rr), excess_kurtosis=ds.sample_excess_kurtosis(rr),
            cumulative=ds.cumulative_return(rr), zero_return_share=float((rr == 0).mean()))
    if any(m.n_obs < 100 for m in metrics.values()):
        notes.append("VaR/CVaR à 99 % estimées sur moins de 100 rendements : la queue de "
                     "distribution repose sur très peu d'observations.")
    return AnalysisResult(metrics, excluded, rets, frequency, ann, rf_annual, benchmark_name,
                          bench_r, notes)
