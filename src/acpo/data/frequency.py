"""Conversion de fréquence des cours (journalier → hebdomadaire / mensuel).

Méthode : dernier cours observé de la période. Une période sans aucune
cotation reste vide (NaN) : aucun cours n'est reporté d'une période à l'autre.
La date du dernier cours de chaque période est conservée pour mesurer
l'ancienneté du cours retenu (cours « figé » d'un titre illiquide).
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from acpo.core.enums import Frequency

_RULE = {Frequency.WEEKLY: "W-FRI", Frequency.MONTHLY: "ME"}


@dataclass(frozen=True, slots=True)
class Resampled:
    prices: pd.DataFrame          # dernier cours de la période
    last_obs: pd.DataFrame        # date du cours retenu
    n_obs: pd.DataFrame           # nombre de séances cotées dans la période
    frequency: Frequency


def resample_prices(prices: pd.DataFrame, frequency: Frequency) -> Resampled:
    if frequency is Frequency.DAILY:
        dates = pd.DataFrame({c: prices.index for c in prices.columns}, index=prices.index)
        return Resampled(prices, dates.where(prices.notna()), prices.notna().astype(int),
                         frequency)
    rule = _RULE[frequency]
    grouped = prices.resample(rule)
    last = grouped.last()
    dates = pd.DataFrame({c: pd.Series(prices.index, index=prices.index).where(prices[c].notna())
                          for c in prices.columns}).resample(rule).max()
    n_obs = grouped.count()
    return Resampled(last, dates, n_obs, frequency)


def staleness_days(res: Resampled) -> pd.DataFrame:
    """Écart en jours entre la fin de période et la date du cours retenu."""
    period_end = pd.Series(res.prices.index, index=res.prices.index)
    out = pd.DataFrame(index=res.prices.index, columns=res.prices.columns, dtype=float)
    for c in res.prices.columns:
        out[c] = (period_end - pd.to_datetime(res.last_obs[c])).dt.days
    return out
