"""Mesures de risque d'un portefeuille (cahier des charges §8).

Hypothèse commune : pondérations constantes (portefeuille rééquilibré à chaque
période) appliquées aux rendements simples périodiques historiques.

VaR / CVaR (pertes positives, sur une période de la fréquence des données) :

* historique : quantile empirique / moyenne des k = (1 − α)·T pires pertes ;
* paramétrique normale : VaR = −(μ + σ·z), CVaR = −μ + σ·φ(z)/(1 − α), z = Φ⁻¹(1 − α) ;
* Cornish-Fisher (VaR « modifiée », Favre et Galeano 2002) :
  z_cf = z + (z² − 1)S/6 + (z³ − 3z)K/24 − (2z³ − 5z)S²/36, VaR = −(μ + σ·z_cf),
  S = skewness, K = kurtosis en excès.
* horizon de h périodes (paramétrique) : μ·h et σ·√h — suppose des rendements
  indépendants et identiquement distribués ; à interpréter avec prudence.

Contributions au risque (décomposition d'Euler) : σ = √(w'Σw),
contribution marginale CM_i = (Σw)_i / σ, contribution C_i = w_i·CM_i, Σ C_i = σ.
Contributions à la CVaR historique : C_i = −w_i × moyenne de r_i sur les k pires
périodes du portefeuille (Σ C_i = CVaR quand k est entier).

Concentration : indice de Herfindahl-Hirschman HHI = Σ w_i², nombre effectif de
titres 1/HHI ; mêmes mesures par secteur.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import norm

from acpo.quant import descriptive as ds


@dataclass(frozen=True, slots=True)
class RiskLevel:
    level: float
    var_hist: float
    cvar_hist: float
    var_normal: float
    cvar_normal: float
    var_cornish_fisher: float


@dataclass(slots=True)
class RiskReport:
    periods_per_year: float
    n_obs: int
    start: pd.Timestamp
    end: pd.Timestamp
    mean_annual: float
    vol_annual: float
    levels: list[RiskLevel]
    max_drawdown: float
    skewness: float
    excess_kurtosis: float
    contributions: pd.DataFrame
    hhi: float
    effective_n: float
    sector_weights: pd.Series
    sector_hhi: float
    portfolio_returns: pd.Series
    horizon: int = 1
    horizon_levels: list[RiskLevel] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def portfolio_returns(weights: pd.Series, returns: pd.DataFrame) -> pd.Series:
    r = returns[list(weights.index)].dropna(how="any")
    return pd.Series(r.to_numpy(dtype=float) @ weights.to_numpy(dtype=float), index=r.index,
                     name="portefeuille")


def normal_var(mu: float, sigma: float, level: float) -> float:
    return float(-(mu + sigma * norm.ppf(1 - level)))


def normal_cvar(mu: float, sigma: float, level: float) -> float:
    z = norm.ppf(1 - level)
    return float(-mu + sigma * norm.pdf(z) / (1 - level))


def cornish_fisher_var(mu: float, sigma: float, skew: float, exkurt: float,
                       level: float) -> float:
    z = norm.ppf(1 - level)
    zcf = (z + (z * z - 1) * skew / 6 + (z ** 3 - 3 * z) * exkurt / 24
           - (2 * z ** 3 - 5 * z) * skew * skew / 36)
    return float(-(mu + sigma * zcf))


def risk_contributions(weights: pd.Series, cov: pd.DataFrame) -> pd.DataFrame:
    w = weights.to_numpy(dtype=float)
    c = cov.loc[weights.index, weights.index].to_numpy(dtype=float)
    sigma = float(np.sqrt(w @ c @ w))
    mcr = c @ w / sigma
    ccr = w * mcr
    return pd.DataFrame({"poids": w, "contribution_marginale": mcr,
                         "contribution": ccr, "part_risque": ccr / sigma},
                        index=weights.index)


def cvar_contributions(weights: pd.Series, returns: pd.DataFrame, level: float) -> pd.Series:
    r = returns[list(weights.index)].dropna(how="any")
    port = r.to_numpy(dtype=float) @ weights.to_numpy(dtype=float)
    k = max(int(np.floor((1 - level) * len(port))), 1)
    worst = np.argsort(port)[:k]
    contrib = -(r.to_numpy(dtype=float)[worst] * weights.to_numpy(dtype=float)).mean(axis=0)
    return pd.Series(contrib, index=weights.index)


def concentration(weights: pd.Series, sectors: Mapping[str, str]) -> tuple[float, float,
                                                                            pd.Series, float]:
    w = weights.abs() / weights.abs().sum()
    hhi = float((w ** 2).sum())
    sec = w.groupby(lambda s: sectors.get(str(s), "Non classé")).sum().sort_values(
        ascending=False)
    return hhi, 1.0 / hhi, sec, float((sec ** 2).sum())


def _levels(mu: float, sigma: float, skew: float, kurt: float, pr: pd.Series | None,
            levels: Sequence[float]) -> list[RiskLevel]:
    out = []
    for a in levels:
        out.append(RiskLevel(a,
                             ds.historical_var(pr, a) if pr is not None else float("nan"),
                             ds.historical_cvar(pr, a) if pr is not None else float("nan"),
                             normal_var(mu, sigma, a), normal_cvar(mu, sigma, a),
                             cornish_fisher_var(mu, sigma, skew, kurt, a)))
    return out


def risk_report(weights: pd.Series, returns: pd.DataFrame, cov_annual: pd.DataFrame,
                periods_per_year: float, sectors: Mapping[str, str], *,
                levels: Sequence[float] = (0.95, 0.99), horizon: int = 1) -> RiskReport:
    if abs(float(weights.sum()) - 1.0) > 1e-6:
        raise ValueError("La somme des pondérations doit être égale à 100 %.")
    pr = portfolio_returns(weights, returns)
    if len(pr) < 20:
        raise ValueError(f"Seulement {len(pr)} périodes communes à tous les titres du "
                         "portefeuille (minimum 20).")
    mu, sigma = float(pr.mean()), float(pr.std(ddof=1))
    skew, kurt = ds.sample_skewness(pr), ds.sample_excess_kurtosis(pr)
    contrib = risk_contributions(weights, cov_annual)
    contrib["contribution_cvar95"] = cvar_contributions(weights, returns, 0.95)
    hhi, eff, sec, sec_hhi = concentration(weights, sectors)
    notes = ["Pondérations supposées constantes (rééquilibrage à chaque période).",
             "Volatilité et contributions au risque calculées avec la matrice de covariance "
             "estimée ; VaR/CVaR historiques avec les rendements observés."]
    if len(pr) < 100:
        notes.append(f"VaR/CVaR à 99 % historiques estimées sur {len(pr)} périodes : la queue "
                     "de distribution repose sur très peu d'observations.")
    hl: list[RiskLevel] = []
    if horizon > 1:
        hl = _levels(mu * horizon, sigma * np.sqrt(horizon), skew / np.sqrt(horizon),
                     kurt / horizon, None, levels)
        notes.append(f"VaR sur {horizon} périodes : règle de la racine du temps (rendements "
                     "supposés indépendants) — l'autocorrélation des titres peu liquides peut "
                     "la rendre optimiste.")
    return RiskReport(periods_per_year, len(pr), pd.Timestamp(pr.index[0]),
                      pd.Timestamp(pr.index[-1]), mu * periods_per_year,
                      float(np.sqrt(weights.to_numpy() @ cov_annual.loc[weights.index,
                                                                        weights.index]
                                    .to_numpy() @ weights.to_numpy())),
                      _levels(mu, sigma, skew, kurt, pr, levels),
                      ds.drawdown(pr).max_drawdown, skew, kurt, contrib, hhi, eff, sec,
                      sec_hhi, pr, horizon, hl, notes)


def liquidity_exposure(weights: pd.Series, capital: float, adv_value: Mapping[str, float],
                       trading_ratio: Mapping[str, float], *, participation: float,
                       max_days: float, min_trading_ratio: float | None = None
                       ) -> pd.DataFrame:
    """Délai de liquidation de chaque ligne : montant / (participation × valeur moyenne
    échangée par séance). Ligne « peu liquide » si délai > ``max_days`` ou taux de séances
    avec échanges < ``min_trading_ratio``."""
    rows = []
    for s, w in weights.items():
        sym = str(s)
        amount = abs(float(w)) * capital
        adv = adv_value.get(sym)
        ratio = trading_ratio.get(sym)
        days = amount / (participation * adv) if adv and adv > 0 else float("inf")
        flag = days > max_days or (min_trading_ratio is not None and ratio is not None
                                   and ratio < min_trading_ratio)
        rows.append({"symbole": sym, "poids": float(w), "montant": amount,
                     "valeur_moyenne": adv if adv is not None else float("nan"),
                     "taux_echange": ratio if ratio is not None else float("nan"),
                     "jours_liquidation": days, "peu_liquide": bool(flag)})
    return pd.DataFrame(rows).set_index("symbole")
