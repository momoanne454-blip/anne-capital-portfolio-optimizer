"""Simulation d'un investissement initial et de versements périodiques sur l'historique,
avec comparaison des politiques de rééquilibrage.

Politiques :
* « Aucun » : chaque versement est réparti selon la cible, jamais de vente ;
* « Calendaire » : retour complet à la cible à chaque versement ;
* « Seuil » : retour à la cible seulement si un écart dépasse le seuil (points de poids).

Hypothèses : achats et ventes fractionnaires au dernier cours de la date (simplification
signalée), coût proportionnel sur les montants négociés, trésorerie non rémunérée,
aucun biais d'anticipation (seuls les cours connus à chaque date sont utilisés).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pandas as pd


class RebalancePolicy(StrEnum):
    NONE = "Aucun rééquilibrage"
    CALENDAR = "Rééquilibrage à chaque versement"
    THRESHOLD = "Rééquilibrage par seuil"


@dataclass(slots=True)
class SimulationResult:
    policy: RebalancePolicy
    value: pd.Series
    invested: pd.Series
    twr: pd.Series
    costs: float
    trades: int


def contribution_dates(index: pd.DatetimeIndex, every_months: int) -> list[pd.Timestamp]:
    """Première date cotée de chaque échéance (tous les ``every_months`` mois)."""
    if every_months <= 0:
        return [index[0]]
    out: list[pd.Timestamp] = []
    start = index[0]
    k = 0
    while True:
        due = start + pd.DateOffset(months=k * every_months)
        pos = int(index.searchsorted(due))
        if pos >= len(index):
            break
        if not out or index[pos] != out[-1]:
            out.append(index[pos])
        k += 1
    return out


def simulate(prices: pd.DataFrame, target: Mapping[str, float], initial: float,
             periodic: float, every_months: int, policy: RebalancePolicy,
             threshold: float = 0.05, fee_rate: float = 0.0) -> SimulationResult:
    syms = [s for s, w in target.items() if w > 0]
    px = prices[syms].dropna(how="any")
    if len(px) < 2:
        raise ValueError("Pas assez de dates où tous les titres de la cible sont cotés.")
    w = np.array([target[s] for s in syms], dtype=float)
    w = w / w.sum()
    ix = pd.DatetimeIndex(px.index)
    dates = contribution_dates(ix, every_months) if periodic > 0 else [ix[0]]
    due = set(dates)
    p = px.to_numpy(dtype=float)
    units = np.zeros(len(syms))
    cash = invested = costs = 0.0
    trades = 0
    vals, inv, twr = [], [], []
    idx = 1.0
    prev_v = 0.0
    for t, d in enumerate(px.index):
        flow = 0.0
        if t == 0:
            flow = initial + (periodic if periodic > 0 and px.index[0] in due else 0.0)
        elif d in due:
            flow = periodic
        price = p[t]
        v_before = float(units @ price) + cash
        if prev_v > 0:
            idx *= v_before / prev_v
        cash += flow
        invested += flow
        value = float(units @ price) + cash
        cur = units * price / value if value > 0 else np.zeros(len(syms))
        rebalance = (policy is RebalancePolicy.CALENDAR and flow > 0) or t == 0 or (
            policy is RebalancePolicy.THRESHOLD and np.abs(cur - w).max() > threshold)
        if rebalance:
            tgt_units = value * w / price
            traded = float(np.abs(tgt_units - units) @ price)
            fee = traded * fee_rate
            units = (value - fee) * w / price
            cash = 0.0
            costs += fee
            trades += 1
        elif flow > 0:
            fee = flow * fee_rate
            units += (flow - fee) * w / price
            cash -= flow
            costs += fee
            trades += 1
        prev_v = float(units @ price) + cash
        vals.append(prev_v)
        inv.append(invested)
        twr.append(idx)
    return SimulationResult(policy, pd.Series(vals, index=ix), pd.Series(inv, index=ix),
                            pd.Series(twr, index=ix), costs, trades)
