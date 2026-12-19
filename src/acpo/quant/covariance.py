"""Estimation de la matrice de variance-covariance et diagnostics numériques.

Méthodes :

* ``SAMPLE`` : covariance d'échantillon (ddof = 1) sur les dates communes à tous
  les titres (cas complets) — toujours semi-définie positive.
* ``LEDOIT_WOLF`` : rétrécissement (shrinkage) vers une cible à variance
  constante, intensité optimale de Ledoit et Wolf (2004) ; recommandé quand le
  nombre d'observations est faible devant le nombre de titres.
* ``OAS`` : Oracle Approximating Shrinkage (Chen et al., 2010).

Toutes les estimations utilisent les cas complets : une covariance « par paires »
(dates différentes pour chaque couple) peut ne pas être semi-définie positive et
n'est donc jamais transmise à l'optimiseur.

Diagnostics : nombre de conditionnement κ = λmax/λmin, plus petite valeur propre,
ratio observations/titres. Une matrice singulière ou mal conditionnée est
signalée ; ``require_well_conditioned`` lève ``IllConditionedMatrixError``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
import pandas as pd

from acpo.core.errors import IllConditionedMatrixError, InsufficientDataError

CONDITION_WARNING = 1e6
CONDITION_LIMIT = 1e10


class CovarianceMethod(StrEnum):
    SAMPLE = "Échantillon"
    LEDOIT_WOLF = "Ledoit-Wolf"
    OAS = "OAS"


@dataclass(frozen=True, slots=True)
class CovarianceEstimate:
    periodic: pd.DataFrame
    periods_per_year: float
    method: CovarianceMethod
    n_obs: int
    start: pd.Timestamp
    end: pd.Timestamp
    shrinkage: float | None
    condition_number: float
    min_eigenvalue: float
    warnings: list[str] = field(default_factory=list)

    @property
    def annual(self) -> pd.DataFrame:
        return self.periodic * self.periods_per_year

    @property
    def volatilities(self) -> pd.Series:
        return pd.Series(np.sqrt(np.diag(self.annual)), index=self.annual.index)

    @property
    def correlation(self) -> pd.DataFrame:
        return cov_to_corr(self.periodic)

    @property
    def well_conditioned(self) -> bool:
        return self.min_eigenvalue > 0 and self.condition_number < CONDITION_LIMIT

    def require_well_conditioned(self) -> None:
        if not self.well_conditioned:
            raise IllConditionedMatrixError(
                f"Matrice de covariance singulière ou mal conditionnée (κ = "
                f"{self.condition_number:.3g}). Réduire le nombre de titres, allonger "
                "l'historique ou utiliser un estimateur à rétrécissement.",
                condition_number=self.condition_number)


def cov_to_corr(cov: pd.DataFrame) -> pd.DataFrame:
    d = np.sqrt(np.diag(cov.to_numpy()))
    with np.errstate(divide="ignore", invalid="ignore"):
        c = cov.to_numpy() / np.outer(d, d)
    np.fill_diagonal(c, 1.0)
    return pd.DataFrame(c, index=cov.index, columns=cov.columns)


def condition_diagnostics(m: np.ndarray) -> tuple[float, float]:
    ev = np.linalg.eigvalsh((m + m.T) / 2.0)
    lo, hi = float(ev[0]), float(ev[-1])
    cond = float("inf") if lo <= hi * 1e-15 else hi / lo
    return cond, lo


def estimate_covariance(returns: pd.DataFrame, periods_per_year: float,
                        method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF, *,
                        min_obs: int = 52) -> CovarianceEstimate:
    data = returns.dropna(how="any")
    n, k = data.shape
    if k < 2:
        raise InsufficientDataError("Au moins deux titres sont nécessaires pour une covariance.",
                                    available=k, required=2)
    if n < min_obs:
        raise InsufficientDataError(
            f"Seulement {n} dates communes à tous les titres (minimum {min_obs}).",
            available=n, required=min_obs)
    x = data.to_numpy(dtype=float)
    shrink: float | None = None
    if method is CovarianceMethod.SAMPLE:
        m = np.cov(x, rowvar=False, ddof=1)
    else:
        from sklearn.covariance import OAS, LedoitWolf

        est = LedoitWolf() if method is CovarianceMethod.LEDOIT_WOLF else OAS()
        est.fit(x)
        # sklearn normalise par n ; on ramène à l'échelle non biaisée (n-1).
        m = est.covariance_ * n / (n - 1)
        shrink = float(est.shrinkage_)
    cond, lo = condition_diagnostics(m)
    warns: list[str] = []
    if n < 2 * k:
        warns.append(f"Peu d'observations ({n}) par rapport au nombre de titres ({k}) : "
                     "estimation instable, un estimateur à rétrécissement est conseillé.")
    if lo <= 0 or not np.isfinite(cond):
        warns.append("Matrice singulière : au moins une combinaison de titres a une variance "
                     "nulle (titres redondants ou cours figés).")
    elif cond >= CONDITION_WARNING:
        warns.append(f"Matrice mal conditionnée (κ = {cond:.3g}) : les optimisations seront "
                     "très sensibles aux erreurs d'estimation.")
    cols = data.columns
    return CovarianceEstimate(pd.DataFrame(m, index=cols, columns=cols), periods_per_year, method,
                              n, pd.Timestamp(data.index[0]), pd.Timestamp(data.index[-1]),
                              shrink, cond, lo, warns)


def pairwise_correlation(returns: pd.DataFrame, min_obs: int = 52) -> tuple[pd.DataFrame,
                                                                          pd.DataFrame]:
    """Corrélations par paires (affichage) et nombre de dates communes de chaque paire.

    Usage descriptif uniquement : une paire avec moins de ``min_obs`` dates
    communes reste vide.
    """
    mask = returns.notna().astype(int)
    common = mask.T @ mask
    corr = returns.corr(min_periods=min_obs)
    return corr, common
