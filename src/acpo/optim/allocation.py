"""Traduction d'une allocation en ordres : nombre d'actions, montants et frais en FCFA.

Méthode : nombre entier d'actions par arrondi inférieur de w × capital / cours,
puis le reliquat est affecté, une action à la fois, au titre le plus en retrait de
sa pondération cible tant que le budget (frais compris) le permet. Les frais sont
calculés avec le barème saisi dans les Paramètres ; sans barème, ils ne sont pas
estimés (et cela est signalé). Positions longues uniquement.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

from acpo.core.config import TransactionCosts


@dataclass(slots=True)
class DiscreteAllocation:
    lines: pd.DataFrame              # cours, actions, montant, frais, poids cible/réel
    invested: float
    fees: float | None
    cash_left: float
    notes: list[str] = field(default_factory=list)


def _fee(amount: float, costs: TransactionCosts | None) -> float:
    if costs is None or not costs.is_set or amount <= 0:
        return 0.0
    f = amount * costs.total_rate()
    return max(f, costs.minimum_fee or 0.0)


def discrete_allocation(weights: pd.Series, prices: pd.Series, capital: float,
                        costs: TransactionCosts | None = None) -> DiscreteAllocation:
    if capital <= 0:
        raise ValueError("Le capital doit être strictement positif.")
    w = weights[weights > 0]
    if (weights < -1e-9).any():
        raise ValueError("Allocation en actions : positions longues uniquement.")
    missing = [s for s in w.index if not (s in prices and prices[s] > 0)]
    if missing:
        raise ValueError("Cours manquant pour : " + ", ".join(missing))
    px = prices.reindex(w.index).astype(float)
    shares = {s: math.floor(w[s] * capital / px[s]) for s in w.index}

    def spent() -> float:
        return sum(shares[s] * px[s] + _fee(shares[s] * px[s], costs) for s in w.index)

    while spent() > capital and any(shares.values()):  # frais : réduire si dépassement
        s = max(shares, key=lambda k: shares[k] * px[k] - w[k] * capital)
        shares[s] -= 1
    progress = True
    while progress:
        progress = False
        gaps = sorted(w.index, key=lambda s: shares[s] * px[s] / capital - w[s])
        for s in gaps:
            shares[s] += 1
            if spent() <= capital:
                progress = True
                break
            shares[s] -= 1
    rows = []
    for s in w.index:
        amt = shares[s] * px[s]
        rows.append({"symbole": s, "cours": px[s], "actions": shares[s], "montant": amt,
                     "frais": _fee(amt, costs), "poids_cible": float(w[s]),
                     "poids_reel": amt / capital})
    lines = pd.DataFrame(rows).set_index("symbole")
    invested = float(lines["montant"].sum())
    fees = float(lines["frais"].sum()) if costs is not None and costs.is_set else None
    notes = []
    if fees is None:
        notes.append("Frais non estimés : renseignez le barème de la SGI dans les Paramètres.")
    zero = [s for s in w.index if shares[s] == 0]
    if zero:
        notes.append("Capital insuffisant pour acheter au moins une action de : "
                     + ", ".join(zero) + ".")
    return DiscreteAllocation(lines, invested, fees, capital - invested - (fees or 0.0), notes)
