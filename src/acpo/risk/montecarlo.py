"""Simulation Monte Carlo de la valeur du portefeuille (cahier des charges §8).

Modèles (rendements simples périodiques, pondérations rééquilibrées à chaque période) :

* ``NORMAL`` : rendements des titres ~ N(μ, Σ) estimés sur l'historique ;
* ``STUDENT`` : loi de Student multivariée de même moyenne et covariance, ν degrés
  de liberté estimés par la méthode des moments sur la kurtosis du portefeuille
  (ν = 4 + 6/K, borné à [3 ; 100]) — queues plus épaisses que la normale ;
* ``BOOTSTRAP`` : tirage avec remise des dates historiques (conserve la dépendance
  entre titres d'une même date et les queues observées, pas l'autocorrélation) ;
* ``BLOCK`` : bootstrap par blocs circulaires de b périodes (conserve en plus une
  partie de l'autocorrélation, utile pour les titres peu liquides).

Graine aléatoire fixée (Paramètres) : les résultats sont reproductibles.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
import pandas as pd

from acpo.quant import descriptive as ds


class MCModel(StrEnum):
    NORMAL = "Normale multivariée"
    STUDENT = "Student-t multivariée"
    BOOTSTRAP = "Bootstrap historique"
    BLOCK = "Bootstrap par blocs"


ASSUMPTIONS = {
    MCModel.NORMAL: ["Rendements des titres gaussiens, de moyenne et covariance historiques.",
                     "Rendements indépendants d'une période à l'autre."],
    MCModel.STUDENT: ["Loi de Student multivariée : queues épaisses, même moyenne et même "
                      "covariance que l'historique.",
                      "Degrés de liberté estimés sur la kurtosis du portefeuille."],
    MCModel.BOOTSTRAP: ["Rendements futurs tirés parmi les dates historiques observées "
                        "(avec remise).", "Dépendance entre titres d'une même date conservée."],
    MCModel.BLOCK: ["Blocs de périodes historiques consécutives tirés avec remise.",
                    "Conserve une partie de l'autocorrélation des rendements."],
}
LIMITS = {
    MCModel.NORMAL: ["Sous-estime la fréquence des pertes extrêmes si les rendements ont des "
                     "queues épaisses.", "Moyennes historiques très incertaines."],
    MCModel.STUDENT: ["Un seul paramètre de queue pour tous les titres.",
                      "Moyennes historiques très incertaines."],
    MCModel.BOOTSTRAP: ["Aucun scénario plus grave que le pire observé.",
                        "Ignore l'autocorrélation (cours figés des titres peu liquides)."],
    MCModel.BLOCK: ["Aucun scénario plus grave que les périodes observées.",
                    "Résultat sensible à la longueur des blocs."],
}


@dataclass(frozen=True, slots=True)
class MCConfig:
    model: MCModel = MCModel.BOOTSTRAP
    horizon: int = 52              # nombre de périodes simulées
    n_paths: int = 10_000
    seed: int = 20260101
    block_size: int = 4


@dataclass(slots=True)
class MCResult:
    config: MCConfig
    fan: pd.DataFrame              # quantiles de la valeur (base 1) à chaque période
    terminal: np.ndarray           # rendement cumulé de chaque trajectoire
    var95: float
    cvar95: float
    var99: float
    cvar99: float
    prob_loss: float
    mean: float
    median: float
    dof: float | None
    n_hist: int
    assumptions: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)


def estimate_dof(port: np.ndarray) -> float:
    k = ds.sample_excess_kurtosis(pd.Series(port))
    if not np.isfinite(k) or k <= 0:
        return 100.0
    return float(np.clip(4 + 6 / k, 3.0, 100.0))


def simulate(weights: pd.Series, returns: pd.DataFrame, config: MCConfig) -> MCResult:
    if config.horizon < 1 or config.n_paths < 100:
        raise ValueError("Horizon d'au moins 1 période et au moins 100 trajectoires requis.")
    r = returns[list(weights.index)].dropna(how="any").to_numpy(dtype=float)
    t, n = r.shape
    if t < 20:
        raise ValueError(f"Seulement {t} périodes historiques communes (minimum 20).")
    w = weights.to_numpy(dtype=float)
    rng = np.random.default_rng(config.seed)
    h, m = config.horizon, config.n_paths
    dof: float | None = None
    if config.model in (MCModel.NORMAL, MCModel.STUDENT):
        mu = r.mean(axis=0)
        cov = np.cov(r, rowvar=False, ddof=1)
        lchol = np.linalg.cholesky(cov + 1e-14 * np.eye(n))
        z = rng.standard_normal((m, h, n)) @ lchol.T
        if config.model is MCModel.STUDENT:
            dof = estimate_dof(r @ w)
            chi = rng.chisquare(dof, size=(m, h, 1))
            z = z * np.sqrt((dof - 2) / chi) if dof > 2 else z
        sims = mu + z
    elif config.model is MCModel.BOOTSTRAP:
        sims = r[rng.integers(0, t, size=(m, h))]
    else:
        b = max(1, min(config.block_size, t))
        n_blocks = -(-h // b)
        starts = rng.integers(0, t, size=(m, n_blocks))
        idx = (starts[:, :, None] + np.arange(b)) % t
        sims = r[idx.reshape(m, -1)[:, :h]]
    port = np.maximum(sims @ w, -0.999)        # perte bornée à −99,9 % par période
    wealth = np.cumprod(1.0 + port, axis=1)
    wealth = np.concatenate([np.ones((m, 1)), wealth], axis=1)
    qs = [0.05, 0.25, 0.5, 0.75, 0.95]
    fan = pd.DataFrame(np.quantile(wealth, qs, axis=0).T, columns=[f"p{int(q * 100)}"
                                                                   for q in qs])
    term = wealth[:, -1] - 1.0
    term_s = pd.Series(term)
    limits = list(LIMITS[config.model])
    if config.model in (MCModel.NORMAL, MCModel.STUDENT):
        limits.append("Pertes bornées à −99,9 % par période (rendements gaussiens non bornés).")
    return MCResult(config, fan, term, ds.historical_var(term_s, 0.95),
                    ds.historical_cvar(term_s, 0.95), ds.historical_var(term_s, 0.99),
                    ds.historical_cvar(term_s, 0.99), float((term < 0).mean()),
                    float(term.mean()), float(np.median(term)), dof, t,
                    [*ASSUMPTIONS[config.model],
                     f"{t} périodes historiques communes ; pondérations rééquilibrées à "
                     "chaque période ; dividendes inclus seulement si les cours sont ajustés."],
                    limits)
