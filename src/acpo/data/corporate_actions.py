"""Ajustement des cours pour opérations sur titres et séries de rentabilité totale.

Convention : un cours ajusté est exprimé dans le nombre d'actions *actuel*.
Pour un fractionnement de ratio r (r actions nouvelles pour 1 ancienne) à la
date t, les cours antérieurs à t sont divisés par r ; les dividendes aussi.

Les augmentations de capital avec droits préférentiels nécessitent le prix de
souscription et la parité : elles ne sont pas ajustées automatiquement et sont
signalées.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from acpo.core.enums import CorporateActionType
from acpo.core.models import CorporateAction, Dividend

_RATIO_TYPES = {CorporateActionType.SPLIT, CorporateActionType.REVERSE_SPLIT,
                CorporateActionType.BONUS_ISSUE}


@dataclass(slots=True)
class AdjustmentResult:
    prices: pd.Series
    factors: pd.Series            # facteur multiplicatif appliqué à chaque date
    warnings: list[str] = field(default_factory=list)


def adjustment_factors(index: pd.DatetimeIndex,
                       actions: Iterable[CorporateAction]) -> tuple[pd.Series, list[str]]:
    factors = pd.Series(1.0, index=index)
    warnings: list[str] = []
    for a in actions:
        if a.action_type in _RATIO_TYPES:
            assert a.ratio is not None
            factors[index < pd.Timestamp(a.effective_date)] /= a.ratio
        elif a.action_type is CorporateActionType.RIGHTS_ISSUE:
            warnings.append(f"{a.symbol} {a.effective_date.isoformat()} : augmentation de "
                            "capital non ajustée automatiquement (prix et parité requis).")
    return factors, warnings


def adjust_prices(prices: pd.Series, actions: Iterable[CorporateAction]) -> AdjustmentResult:
    idx = pd.DatetimeIndex(prices.index)
    factors, warnings = adjustment_factors(idx, actions)
    return AdjustmentResult(prices * factors.to_numpy(), factors, warnings)


def total_return_index(prices: pd.Series, dividends: Iterable[Dividend],
                       actions: Iterable[CorporateAction] = (), *, use_net: bool = False,
                       base: float = 100.0) -> tuple[pd.Series, list[str]]:
    """Indice de rentabilité totale (dividendes réinvestis à la date ex).

    R(t) = [P(t) + D(t)] / P(t−1) − 1, sur cours ajustés. Les trous de cotation
    ne sont pas comblés : le rendement est calculé entre observations successives.
    Un dividende dont la date ex ne correspond à aucune séance cotée est
    rattaché à la séance suivante (signalé).
    """
    acts = list(actions)
    p = prices.dropna()
    adj = adjust_prices(p, acts)
    ap = adj.prices
    warnings = list(adj.warnings)
    div = pd.Series(0.0, index=ap.index)
    for d in dividends:
        amount = d.net_amount if use_net and d.net_amount is not None else d.gross_amount
        ts = pd.Timestamp(d.ex_date)
        pos = int(ap.index.searchsorted(ts))
        if pos >= len(ap.index) or pos == 0:
            warnings.append(f"Dividende {d.symbol} du {d.ex_date.isoformat()} hors de la "
                            "période de cotation : ignoré.")
            continue
        if ap.index[pos] != ts:
            warnings.append(f"Dividende {d.symbol} : date ex {d.ex_date.isoformat()} sans "
                            f"cotation, rattaché au {ap.index[pos].date().isoformat()}.")
        factor = float(adj.factors.iloc[pos]) if ap.index[pos] >= ts else 1.0
        div.iloc[pos] += amount * factor
    gross = (ap + div) / ap.shift(1)
    tri = base * gross.fillna(1.0).cumprod()
    tri.iloc[0] = base
    return tri.astype(float), warnings


def simple_from_index(series: pd.Series) -> pd.Series:
    return series / series.shift(1) - 1.0


def check_unadjusted_splits(prices: pd.Series, candidates: Iterable[float] = (2, 3, 4, 5, 10, 20,
                                                                             50, 100),
                            tolerance: float = 0.05) -> list[tuple[pd.Timestamp, float]]:
    """Repère des variations ≈ 1/r ou r (fractionnement non déclaré probable)."""
    p = prices.dropna()
    ratio = (p / p.shift(1)).dropna()
    hits = []
    for d, x in ratio.items():
        for r in candidates:
            for target in (1.0 / r, float(r)):
                if abs(np.log(x) - np.log(target)) < tolerance:
                    hits.append((pd.Timestamp(str(d)), float(target)))
    return hits
