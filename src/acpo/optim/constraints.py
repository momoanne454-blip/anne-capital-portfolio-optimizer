"""Contraintes d'investissement (cahier des charges §7).

Conventions :

* pondérations en proportion du capital (0,10 = 10 %), somme = 1 ;
* ``min_weight`` s'applique aux titres **détenus** (contrainte semi-continue :
  un titre est soit absent, soit au moins à ``min_weight``) ; elle requiert des
  variables binaires, comme le nombre minimal/maximal de titres ;
* positions courtes : interdites par défaut ; les autoriser implique un effet de
  levier (exposition brute Σ|w| > 1), qui doit donc être explicitement autorisé
  avec une exposition brute maximale ;
* ``asset_caps`` : plafonds propres à certains titres (ex. plafond de liquidité
  calculé à partir des volumes échangés) ; ils s'ajoutent à ``max_weight`` ;
* rendement cible et volatilité maximale sont annuels.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True, slots=True)
class PortfolioConstraints:
    min_weight: float = 0.0
    max_weight: float = 1.0
    long_only: bool = True
    allow_leverage: bool = False
    max_gross_exposure: float = 1.0
    sector_max: float | None = None
    sectors: Mapping[str, str] = field(default_factory=dict)   # symbole → secteur
    min_assets: int | None = None
    max_assets: int | None = None
    asset_caps: Mapping[str, float] = field(default_factory=dict)
    cap_reasons: Mapping[str, str] = field(default_factory=dict)  # motif de chaque plafond
    target_return: float | None = None
    max_volatility: float | None = None

    @property
    def needs_integer(self) -> bool:
        return (self.min_weight > 0 or self.min_assets is not None
                or self.max_assets is not None)

    def upper_bounds(self, symbols: Sequence[str]) -> np.ndarray:
        return np.array([min(self.max_weight, self.asset_caps.get(s, np.inf)) for s in symbols])

    def lower_bounds(self, symbols: Sequence[str]) -> np.ndarray:
        """Borne inférieure continue (0 en long-only ; −plafond si ventes à découvert)."""
        if self.long_only:
            return np.zeros(len(symbols))
        return -self.upper_bounds(symbols)

    def sector_groups(self, symbols: Sequence[str]) -> dict[str, list[int]]:
        groups: dict[str, list[int]] = {}
        for i, s in enumerate(symbols):
            groups.setdefault(self.sectors.get(s, "Non classé"), []).append(i)
        return groups
