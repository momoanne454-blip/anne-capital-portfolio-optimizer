"""Ordres de rééquilibrage vers une allocation cible, en nombre entier d'actions."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import pandas as pd


@dataclass(slots=True)
class RebalancePlan:
    orders: pd.DataFrame        # symbole : poids actuel, cible, quantité (+ achat / − vente)…
    cash_after: float
    fees: float
    notes: list[str]


def rebalance_orders(quantities: Mapping[str, float], prices: Mapping[str, float], cash: float,
                     target: Mapping[str, float], fee_rate: float = 0.0) -> RebalancePlan:
    """Ventes d'abord (libèrent la trésorerie), puis achats arrondis à l'action inférieure
    pour ne jamais créer de découvert. Les titres sans cours sont laissés en l'état."""
    notes: list[str] = []
    syms = sorted(set(quantities) | {s for s, w in target.items() if w > 0})
    no_price = [s for s in syms if s not in prices or prices[s] <= 0]
    if no_price:
        notes.append("Sans cours connu, laissés en l'état : " + ", ".join(no_price) + ".")
    tradable = [s for s in syms if s not in no_price]
    value = cash + sum(quantities.get(s, 0.0) * prices[s] for s in tradable)
    tw = sum(target.get(s, 0.0) for s in tradable)
    if tw <= 0:
        raise ValueError("La cible ne contient aucun titre disposant d'un cours.")
    if abs(tw - 1.0) > 1e-6:
        notes.append(f"Cible renormalisée sur les titres cotés ({tw:.2%} → 100 %).")
    rows = {}
    cash_after = cash
    fees = 0.0
    sells: dict[str, float] = {}
    buys: dict[str, float] = {}
    for s in tradable:
        cur_q = quantities.get(s, 0.0)
        tgt_val = value * target.get(s, 0.0) / tw
        delta = tgt_val / prices[s] - cur_q
        if delta < 0:   # cible nulle : tout vendre ; sinon actions entières
            sells[s] = cur_q if target.get(s, 0.0) <= 0 else min(cur_q,
                                                                 math.floor(-delta + 1e-9))
        elif delta > 0:
            buys[s] = delta
    for s, q in sells.items():
        if q > 0:
            amount = q * prices[s]
            fees += amount * fee_rate
            cash_after += amount * (1 - fee_rate)
    for s, d in sorted(buys.items(), key=lambda kv: -kv[1] * prices[kv[0]]):
        unit = prices[s] * (1 + fee_rate)
        q = min(math.floor(d + 1e-9), math.floor(cash_after / unit + 1e-9))
        if q > 0:
            buys[s] = q
            cash_after -= q * unit
            fees += q * prices[s] * fee_rate
        else:
            buys[s] = 0
    for s in tradable:
        q = -sells.get(s, 0) if s in sells else buys.get(s, 0)
        cur = quantities.get(s, 0.0)
        rows[s] = {"poids_actuel": cur * prices[s] / value if value else 0.0,
                   "poids_cible": target.get(s, 0.0) / tw,
                   "quantite_actuelle": cur, "ordre": float(q), "cours": prices[s],
                   "montant": q * prices[s],
                   "poids_apres": (cur + q) * prices[s] / value if value else 0.0}
    orders = pd.DataFrame(rows).T
    if not orders.empty:
        orders = orders.sort_values("montant")
    return RebalancePlan(orders, cash_after, fees, notes)
