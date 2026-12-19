"""Rendements périodiques et base d'annualisation.

Formules (cahier des charges §4) :

* rendement simple : R(t) = P(t) / P(t-1) - 1
* rendement logarithmique : r(t) = ln[P(t) / P(t-1)]

Traitement des trous : un rendement n'est calculé qu'entre deux cours
**consécutifs** de la série (aucun cours n'est reporté). Deux politiques :

* ``GapPolicy.DROP`` (défaut) : si P(t-1) manque, R(t) est vide ;
* ``GapPolicy.SPAN`` : R(t) couvre la période depuis le dernier cours observé.
  Le rendement est conservé mais porte sur plusieurs périodes ; le nombre de
  périodes couvertes est renvoyé pour que l'appelant puisse le signaler.

Annualisation : E(R) annuel = moyenne périodique × N ; σ annuel = σ périodique
× √N. N vient de la fréquence (52, 12) ou, en journalier, du calendrier de
cotation **observé** (jamais 252 par hypothèse).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd

from acpo.core.enums import Frequency, ReturnType
from acpo.core.errors import InsufficientDataError
from acpo.data.calendar import market_calendar, sessions_per_year


class GapPolicy(StrEnum):
    DROP = "ignorer"
    SPAN = "couvrir"


@dataclass(frozen=True, slots=True)
class Returns:
    data: pd.DataFrame            # rendements (lignes = dates, colonnes = titres)
    periods_spanned: pd.DataFrame  # nombre de périodes couvertes par chaque rendement
    kind: ReturnType
    frequency: Frequency
    gap_policy: GapPolicy


def compute_returns(prices: pd.DataFrame, kind: ReturnType = ReturnType.SIMPLE, *,
                    frequency: Frequency = Frequency.DAILY,
                    gap_policy: GapPolicy = GapPolicy.DROP) -> Returns:
    """Rendements à partir d'une matrice de cours (index trié de dates)."""
    if not prices.index.is_monotonic_increasing:
        raise ValueError("L'index des cours doit être trié par date croissante.")
    if (prices <= 0).any().any():
        raise ValueError("Cours nul ou négatif : rendement non défini.")
    px = prices.astype(float)
    out = pd.DataFrame(index=px.index, columns=px.columns, dtype=float)
    spans = pd.DataFrame(0, index=px.index, columns=px.columns, dtype=int)
    pos = pd.Series(np.arange(len(px)), index=px.index)
    for c in px.columns:
        s = px[c]
        if gap_policy is GapPolicy.DROP:
            prev = s.shift(1)
            span = pd.Series(np.where(s.notna() & prev.notna(), 1, 0), index=s.index)
        else:
            obs = s.dropna()
            prev = obs.shift(1).reindex(s.index)
            p_obs = pos[obs.index]
            span = (p_obs - p_obs.shift(1)).reindex(s.index).fillna(0).astype(float)
        ratio = s / prev
        out[c] = np.log(ratio) if kind is ReturnType.LOG else ratio - 1.0
        spans[c] = span.where(out[c].notna(), 0).astype(int)
    return Returns(out.iloc[1:], spans.iloc[1:], kind, frequency, gap_policy)


def log_to_simple(r: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(np.expm1(r.to_numpy(dtype=float)), index=r.index, columns=r.columns)


def simple_to_log(r: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame(np.log1p(r.to_numpy(dtype=float)), index=r.index, columns=r.columns)


@dataclass(frozen=True, slots=True)
class Annualization:
    periods_per_year: float
    method: str

    @property
    def sqrt(self) -> float:
        return float(np.sqrt(self.periods_per_year))


def annualization_for(frequency: Frequency, prices: pd.DataFrame | None = None) -> Annualization:
    """Facteur N selon la fréquence ; mesuré sur le calendrier observé en journalier."""
    nominal = frequency.nominal_periods_per_year
    if nominal is not None:
        return Annualization(float(nominal), f"{frequency.label.lower()} : {nominal} périodes/an")
    if prices is None or prices.empty:
        raise InsufficientDataError("Données journalières : le nombre de séances annuelles "
                                    "doit être mesuré sur un calendrier observé.",
                                    available=0, required=20)
    spy = sessions_per_year(market_calendar(prices))
    return Annualization(spy.value, f"journalière : {spy.value:.1f} séances/an ({spy.method})")
