"""Modèle de Black-Litterman (He et Litterman, 1999).

1. Rendements excédentaires implicites d'équilibre : Π = δ Σ w_marché
   (w_marché : poids de capitalisation boursière des titres de l'univers).
2. Vues de l'analyste : P (k × n), Q (k rendements annuels **totaux**,
   convertis en excédentaires par soustraction de Rf), confiance c ∈ ]0 ; 1[.
   Incertitude des vues : Ω = diag(P τΣ P') × (1 − c)/c  (c = 50 % : Ω = diag(P τΣ P')).
3. A posteriori : μ_BL = [(τΣ)⁻¹ + P'Ω⁻¹P]⁻¹ [(τΣ)⁻¹Π + P'Ω⁻¹Q]
                  Σ_BL = Σ + [(τΣ)⁻¹ + P'Ω⁻¹P]⁻¹
   Les rendements renvoyés sont totaux : μ_BL + Rf.

Le modèle n'est **jamais** lancé avec des paramètres non justifiés : τ, δ et les
capitalisations doivent porter une source (et une date pour les capitalisations),
et au moins une vue doit être saisie ; sinon ``validate`` renvoie les motifs du refus.
δ peut être estimé à partir de l'historique de l'indice : δ = (E[Rm] − Rf)/σm²
(``implied_risk_aversion``), la source indique alors l'indice et la période.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd


@dataclass(frozen=True, slots=True)
class View:
    """Vue : Σ poids × rendement des titres = q (annuel). Vue absolue : un seul titre, poids 1 ;
    vue relative : +1 / −1 (« A surperformera B de q »)."""

    weights: Mapping[str, float]
    q: float
    confidence: float = 0.5
    label: str = ""


@dataclass(frozen=True, slots=True)
class BLParameters:
    tau: float | None = None
    tau_source: str = ""
    risk_aversion: float | None = None
    risk_aversion_source: str = ""
    market_caps: Mapping[str, float] = field(default_factory=dict)
    caps_date: date | None = None
    caps_source: str = ""
    views: Sequence[View] = ()

    def validate(self, symbols: Sequence[str]) -> list[str]:
        out: list[str] = []
        if self.tau is None or not 0 < self.tau <= 1:
            out.append("τ (incertitude sur l'équilibre) doit être renseigné dans ]0 ; 1].")
        elif not self.tau_source.strip():
            out.append("Justifiez la valeur de τ (référence méthodologique).")
        if self.risk_aversion is None or self.risk_aversion <= 0:
            out.append("Le coefficient d'aversion au risque δ doit être renseigné (> 0).")
        elif not self.risk_aversion_source.strip():
            out.append("Indiquez la source ou la méthode d'estimation de δ.")
        missing = [s for s in symbols if not self.market_caps.get(s, 0) > 0]
        if missing:
            out.append("Capitalisations boursières manquantes pour : " + ", ".join(missing)
                       + ". Black-Litterman requiert les poids de marché de tous les titres.")
        if self.market_caps and (self.caps_date is None or not self.caps_source.strip()):
            out.append("Les capitalisations doivent être datées et sourcées.")
        if not self.views:
            out.append("Saisissez au moins une vue : sans vue, Black-Litterman se réduit aux "
                       "rendements d'équilibre.")
        for v in self.views:
            tag = v.label or f"{v.q:.2%}"
            unknown = [s for s in v.weights if s not in symbols]
            if unknown:
                out.append(f"Vue « {tag} » : titres hors univers ({', '.join(unknown)}).")
            if not 0 < v.confidence < 1:
                out.append(f"Vue « {tag} » : la confiance doit être dans ]0 % ; 100 %[.")
            if not any(abs(x) > 0 for x in v.weights.values()):
                out.append(f"Vue « {tag} » : aucun titre concerné.")
        return out


@dataclass(frozen=True, slots=True)
class BLPosterior:
    pi: pd.Series            # rendements excédentaires d'équilibre (annuels)
    mu: pd.Series            # rendements totaux a posteriori (annuels)
    cov: pd.DataFrame        # covariance a posteriori
    market_weights: pd.Series


def implied_risk_aversion(market_returns: pd.Series, periods_per_year: float,
                          rf: float) -> float:
    r = market_returns.dropna()
    excess = float(r.mean()) * periods_per_year - rf
    var = float(r.var(ddof=1)) * periods_per_year
    return excess / var


def posterior(cov: pd.DataFrame, params: BLParameters, rf: float) -> BLPosterior:
    syms = [str(s) for s in cov.index]
    problems = params.validate(syms)
    if problems:
        raise ValueError(" ".join(problems))
    assert params.tau is not None and params.risk_aversion is not None
    s = cov.to_numpy(dtype=float)
    caps = np.array([params.market_caps[x] for x in syms], dtype=float)
    w_mkt = caps / caps.sum()
    pi = params.risk_aversion * s @ w_mkt
    p = np.array([[v.weights.get(x, 0.0) for x in syms] for v in params.views], dtype=float)
    q = np.array([v.q - rf * float(sum(v.weights.values())) for v in params.views])
    ts = params.tau * s
    conf = np.array([v.confidence for v in params.views])
    omega = np.diag(np.diag(p @ ts @ p.T) * (1 - conf) / conf)
    ts_inv = np.linalg.inv(ts)
    m = np.linalg.inv(ts_inv + p.T @ np.linalg.inv(omega) @ p)
    mu_ex = m @ (ts_inv @ pi + p.T @ np.linalg.inv(omega) @ q)
    return BLPosterior(pd.Series(pi, index=syms), pd.Series(mu_ex + rf, index=syms),
                       pd.DataFrame(s + m, index=syms, columns=syms),
                       pd.Series(w_mkt, index=syms))
