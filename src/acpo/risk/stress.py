"""Tests de résistance (stress tests) et analyse de scénarios (cahier des charges §8).

Les chocs sont appliqués aux rendements simples ; la perte du portefeuille est
linéaire en ses positions : R_p = Σ w_i·choc_i. Les scénarios hypothétiques sont
définis par l'utilisateur (aucun choc n'est présenté comme une prévision) ; le
scénario historique rejoue la pire période réellement observée.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from acpo.risk.measures import normal_var


@dataclass(slots=True)
class StressResult:
    name: str
    description: str
    portfolio_return: float
    by_asset: pd.Series                      # contribution de chaque titre au rendement
    assumptions: list[str] = field(default_factory=list)

    def loss(self, capital: float) -> float:
        return -self.portfolio_return * capital


def _pc(x: float, d: int = 1, sign: bool = True) -> str:
    """Pourcentage au format français : -0.1 → « −10,0 % »."""
    v = f"{x * 100:+.{d}f}" if sign else f"{x * 100:.{d}f}"
    return v.replace(".", ",").replace("-", "−") + "\u00a0%"


def _result(name: str, desc: str, weights: pd.Series, shocks: pd.Series,
            assumptions: list[str]) -> StressResult:
    contrib = weights * shocks.reindex(weights.index).fillna(0.0)
    return StressResult(name, desc, float(contrib.sum()), contrib, assumptions)


def uniform_shock(weights: pd.Series, shock: float) -> StressResult:
    return _result(f"Baisse générale de {_pc(abs(shock), 0, sign=False)}",
                   f"Tous les titres varient de {_pc(shock)}.", weights,
                   pd.Series(shock, index=weights.index),
                   ["Scénario hypothétique : même variation pour tous les titres."])


def sector_shock(weights: pd.Series, sectors: Mapping[str, str], sector: str,
                 shock: float) -> StressResult:
    s = pd.Series({k: shock if sectors.get(str(k)) == sector else 0.0 for k in weights.index})
    return _result(f"Choc {sector} {_pc(shock, 0)}", f"Titres du secteur « {sector} » : "
                   f"{_pc(shock)} ; autres titres inchangés.", weights, s,
                   ["Scénario hypothétique sectoriel ; aucune contagion aux autres secteurs."])


def beta_shock(weights: pd.Series, betas: Mapping[str, float | None], market_shock: float,
               index_name: str) -> StressResult:
    missing = [str(s) for s in weights.index if betas.get(str(s)) is None]
    s = pd.Series({k: (betas.get(str(k)) if betas.get(str(k)) is not None else 1.0)
                   for k in weights.index}, dtype=float) * market_shock
    notes = [f"Variation de chaque titre = bêta × variation de l'indice {index_name} "
             f"({_pc(market_shock)}) ; risque spécifique ignoré."]
    if missing:
        notes.append("Bêta indisponible (supposé égal à 1) : " + ", ".join(missing) + ".")
    return _result(f"Krach de l'indice {_pc(market_shock, 0)} (bêtas)",
                   f"L'indice {index_name} varie de {_pc(market_shock)}.", weights, s, notes)


def historical_worst(weights: pd.Series, returns: pd.DataFrame, window: int
                     ) -> StressResult | None:
    """Pire rendement cumulé du portefeuille sur ``window`` périodes consécutives observées."""
    r = returns[list(weights.index)].dropna(how="any")
    if len(r) < window + 1:
        return None
    w = weights.to_numpy(dtype=float)
    growth = np.log1p(r.to_numpy(dtype=float) @ w)
    roll = pd.Series(growth).rolling(window).sum().to_numpy()
    pos = int(np.nanargmin(roll))
    seg = r.iloc[pos - window + 1:pos + 1]
    cum_asset = (1 + seg).prod() - 1
    port_cum = float(np.expm1(roll[pos]))
    contrib = weights * cum_asset
    return StressResult(f"Pire période historique ({window} période{'s' if window > 1 else ''})",
                        f"Du {seg.index[0]:%d/%m/%Y} au {seg.index[-1]:%d/%m/%Y} : "
                        f"{_pc(port_cum)} pour le portefeuille.", port_cum, contrib,
                        ["Scénario historique réellement observé ; contributions par titre "
                         "calculées sans rééquilibrage sur la période (approximation)."])


def correlation_sensitivity(weights: pd.Series, cov_annual: pd.DataFrame, periods_per_year: float,
                            mu_periodic: float, lambdas: Sequence[float] = (0, .25, .5, .75, 1),
                            level: float = 0.95) -> pd.DataFrame:
    """Volatilité et VaR normale quand les corrélations se rapprochent de 1 :
    ρ(λ) = (1 − λ)·ρ + λ (les diversifications disparaissent dans les crises)."""
    syms = list(weights.index)
    c = cov_annual.loc[syms, syms].to_numpy(dtype=float)
    vol = np.sqrt(np.diag(c))
    rho = c / np.outer(vol, vol)
    w = weights.to_numpy(dtype=float)
    rows = []
    for lam in lambdas:
        r2 = (1 - lam) * rho + lam * np.ones_like(rho)
        np.fill_diagonal(r2, 1.0)
        sig = float(np.sqrt(w @ (r2 * np.outer(vol, vol)) @ w))
        sig_p = sig / np.sqrt(periods_per_year)
        rows.append({"lambda": lam, "correlation_moyenne": float(
            r2[np.triu_indices(len(syms), 1)].mean()) if len(syms) > 1 else 1.0,
            "volatilite": sig, "var95": normal_var(mu_periodic, sig_p, level)})
    return pd.DataFrame(rows).set_index("lambda")
