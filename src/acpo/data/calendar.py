"""Calendrier de cotation observé et nombre de séances annuelles.

On ne suppose pas 252 séances par an : le nombre de séances est mesuré sur le
calendrier réellement observé (dates où au moins une fraction des titres cote).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from acpo.core.errors import InsufficientDataError


def market_calendar(prices: pd.DataFrame, min_fraction: float = 0.0) -> pd.DatetimeIndex:
    """Dates de séance : au moins une cotation (ou une fraction ``min_fraction`` des titres)."""
    if prices.empty:
        return pd.DatetimeIndex([], name="date")
    counts = prices.notna().sum(axis=1)
    keep = counts > max(0.0, min_fraction * prices.shape[1]) if min_fraction else counts > 0
    return pd.DatetimeIndex(prices.index[keep.to_numpy()], name="date").sort_values()


@dataclass(frozen=True, slots=True)
class SessionsPerYear:
    value: float
    method: str          # « médiane des années complètes » ou « extrapolation »
    years_used: tuple[int, ...]


def sessions_per_year(calendar: pd.DatetimeIndex) -> SessionsPerYear:
    """Nombre de séances par an estimé sur le calendrier observé.

    Méthode principale : médiane du nombre de séances des années civiles
    complètes (première séance avant le 15 janvier, dernière après le 15 décembre).
    À défaut, extrapolation à partir de la densité de séances sur la période.
    """
    if len(calendar) < 20:
        raise InsufficientDataError("Calendrier trop court pour estimer le nombre de séances "
                                    "annuelles.", available=len(calendar), required=20)
    s = pd.Series(1, index=calendar)
    full: list[int] = []
    counts: list[int] = []
    for year, grp in s.groupby(calendar.year):
        first, last = grp.index.min(), grp.index.max()
        if first.month == 1 and first.day <= 15 and last.month == 12 and last.day >= 15:
            full.append(int(year))
            counts.append(len(grp))
    if full:
        return SessionsPerYear(float(pd.Series(counts).median()),
                               "médiane des années complètes", tuple(full))
    span_days = (calendar.max() - calendar.min()).days + 1
    value = len(calendar) * 365.25 / span_days
    return SessionsPerYear(value, "extrapolation", ())
