"""Ratios de performance ajustés du risque : Sharpe, Sortino, bêta, alpha de Jensen.

Formules (toutes en base annuelle, N = périodes par an, Rf = taux annuel) :

* Sharpe = (E(R)·N − Rf) / (σ·√N)                             (cahier des charges §6.B)
* Sortino = (E(R)·N − Rf) / DD, avec DD = √(moyenne[min(R − Rf/N, 0)²])·√N
  (semi-écart sous le rendement minimal acceptable Rf/N, sur toutes les périodes)
* Bêta = Cov(Ri, Rm) / Var(Rm)
* Alpha de Jensen : régression MCO (Ri − Rf/N) = α + β(Rm − Rf/N) + ε ;
  alpha annuel = α·N. La statistique t et la p-value de α sont fournies : un
  alpha non significatif ne doit pas être interprété comme une surperformance.

Sans taux sans risque documenté, Sharpe, Sortino et alpha ne sont **pas**
calculés (valeur ``None`` et motif) : aucun taux n'est supposé.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

NO_RF = "Taux sans risque non renseigné (Paramètres) : indicateur non calculé."


def sharpe_ratio(mean_periodic: float, std_periodic: float, periods_per_year: float,
                 rf_annual: float) -> float:
    if not std_periodic > 0:
        return float("nan")
    vol = std_periodic * float(np.sqrt(periods_per_year))
    return (mean_periodic * periods_per_year - rf_annual) / vol


def downside_deviation(returns: pd.Series, mar_periodic: float, periods_per_year: float) -> float:
    r = returns.dropna().to_numpy(dtype=float)
    if r.size == 0:
        return float("nan")
    d = np.minimum(r - mar_periodic, 0.0)
    return float(np.sqrt(np.mean(d * d)) * np.sqrt(periods_per_year))


def sortino_ratio(returns: pd.Series, periods_per_year: float, rf_annual: float) -> float:
    dd = downside_deviation(returns, rf_annual / periods_per_year, periods_per_year)
    if not dd > 0:
        return float("nan")
    return (float(returns.dropna().mean()) * periods_per_year - rf_annual) / dd


@dataclass(frozen=True, slots=True)
class MarketModel:
    beta: float
    alpha_annual: float | None      # None sans taux sans risque
    alpha_tstat: float | None
    alpha_pvalue: float | None
    r_squared: float
    n_obs: int


def market_model(asset: pd.Series, market: pd.Series, periods_per_year: float,
                 rf_annual: float | None, min_obs: int = 10) -> MarketModel | None:
    """Bêta (toujours) et alpha de Jensen (si Rf documenté) sur les dates communes."""
    df = pd.concat([asset, market], axis=1, join="inner").dropna()
    n = len(df)
    if n < min_obs or df.iloc[:, 1].var(ddof=1) <= 0:
        return None
    y = df.iloc[:, 0].to_numpy(dtype=float)
    x = df.iloc[:, 1].to_numpy(dtype=float)
    rf_p = (rf_annual or 0.0) / periods_per_year
    import statsmodels.api as sm

    res = sm.OLS(y - rf_p, sm.add_constant(x - rf_p)).fit()
    beta = float(res.params[1])
    r2 = float(res.rsquared)
    if rf_annual is None:
        return MarketModel(beta, None, None, None, r2, n)
    return MarketModel(beta, float(res.params[0]) * periods_per_year, float(res.tvalues[0]),
                       float(res.pvalues[0]), r2, n)
