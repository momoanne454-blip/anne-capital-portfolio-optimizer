"""Statistiques descriptives par titre : moments, drawdown, VaR/CVaR historiques.

Conventions (documentées et testées) :

* Moyenne et variance : estimateurs d'échantillon (variance non biaisée, ddof = 1).
* Skewness : coefficient d'asymétrie d'échantillon ajusté (Fisher-Pearson, G1).
* Kurtosis : kurtosis **en excès** ajustée (G2) ; 0 pour une loi normale.
* Maximum drawdown : plus forte baisse, en %, d'une valeur liquidative
  V(t) = Π(1 + R) depuis son plus haut antérieur (rendements simples).
* VaR historique au niveau α : perte L telle que P(R ≤ -L) = 1 - α, estimée par le
  quantile empirique (interpolation linéaire) ; exprimée en perte positive, sur
  **une période** de la fréquence des données.
* CVaR (Expected Shortfall) : moyenne des k = (1 − α)·T plus fortes pertes, la
  dernière étant comptée pour sa fraction si k n'est pas entier (Acerbi et
  Tasche, 2002). C'est exactement la quantité minimisée par la formulation de
  Rockafellar et Uryasev ; elle reste stable en cas d'égalités entre scénarios.
  CVaR ≥ VaR.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class Drawdown:
    max_drawdown: float          # valeur négative, ex. -0,35 = -35 %
    peak: pd.Timestamp | None
    trough: pd.Timestamp | None
    recovery: pd.Timestamp | None  # None : plus haut non retrouvé
    series: pd.Series


def wealth_index(simple_returns: pd.Series) -> pd.Series:
    r = simple_returns.dropna()
    return (1.0 + r).cumprod()


def cumulative_return(simple_returns: pd.Series) -> float:
    r = simple_returns.dropna().to_numpy(dtype=float)
    return float(np.prod(1.0 + r) - 1.0) if r.size else float("nan")


def drawdown(simple_returns: pd.Series) -> Drawdown:
    w = wealth_index(simple_returns)
    if w.empty:
        return Drawdown(float("nan"), None, None, None, w)
    # Valeur initiale 1 avant la première période : une baisse immédiate compte.
    v = np.concatenate([[1.0], w.to_numpy(dtype=float)])
    peak_val = np.maximum.accumulate(v)
    dd = v / peak_val - 1.0
    dd_series = pd.Series(dd[1:], index=w.index)
    i_trough = int(np.argmin(dd))
    mdd = float(dd[i_trough])
    if mdd == 0.0:
        return Drawdown(0.0, None, None, None, dd_series)
    i_peak = int(np.argmax(v[: i_trough + 1]))
    later = np.nonzero(v[i_trough:] >= v[i_peak])[0]
    if not isinstance(w.index, pd.DatetimeIndex):   # série sans dates : niveau seul
        return Drawdown(mdd, None, None, None, dd_series)
    dates = [w.index[0] - pd.Timedelta(days=1), *w.index]
    recovery = pd.Timestamp(dates[i_trough + int(later[0])]) if later.size else None
    return Drawdown(mdd, pd.Timestamp(dates[i_peak]), pd.Timestamp(dates[i_trough]), recovery,
                    dd_series)


def historical_var(returns: pd.Series, level: float = 0.95) -> float:
    if not 0.5 < level < 1.0:
        raise ValueError("Le niveau de confiance doit être compris entre 50 % et 100 %.")
    r = returns.dropna().to_numpy(dtype=float)
    if r.size == 0:
        return float("nan")
    return float(-np.quantile(r, 1.0 - level))


def historical_cvar(returns: pd.Series | np.ndarray, level: float = 0.95) -> float:
    r = (returns.dropna().to_numpy(dtype=float) if isinstance(returns, pd.Series)
         else np.asarray(returns, dtype=float))
    if r.size == 0:
        return float("nan")
    losses = np.sort(-r)[::-1]                 # pertes, de la plus forte à la plus faible
    k = (1.0 - level) * r.size
    whole = int(np.floor(k + 1e-12))
    total = float(losses[:whole].sum())
    frac = k - whole
    if frac > 1e-12 and whole < losses.size:
        total += frac * float(losses[whole])
    if k < 1e-12:
        return float(losses[0])
    return total / k


def sample_skewness(x: pd.Series) -> float:
    v = x.dropna().to_numpy(dtype=float)
    if v.size < 3:
        return float("nan")
    from scipy.stats import skew

    return float(skew(v, bias=False))


def sample_excess_kurtosis(x: pd.Series) -> float:
    v = x.dropna().to_numpy(dtype=float)
    if v.size < 4:
        return float("nan")
    from scipy.stats import kurtosis

    return float(kurtosis(v, fisher=True, bias=False))
