"""Résultat d'optimisation et vérification a posteriori.

Règle du cahier des charges : une allocation n'est présentée comme optimale
que si (1) le solveur a convergé avec le statut « optimal » et (2) toutes les
contraintes sont vérifiées sur la solution renvoyée. Sinon le statut l'indique.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from acpo.core.enums import SolverStatus
from acpo.optim.constraints import PortfolioConstraints

TOL = 1e-6          # tolérance de vérification des contraintes
ZERO = 1e-7         # en dessous : pondération considérée nulle
HOLDING = 1e-5      # ligne affichée comme détenue (0,001 %) ; en deçà : résidu du solveur


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    ok: bool
    detail: str


@dataclass(slots=True)
class OptimizationResult:
    method: str
    status: SolverStatus
    weights: pd.Series | None
    expected_return: float | None = None     # annuel
    volatility: float | None = None          # annuelle
    sharpe: float | None = None
    cvar: float | None = None                # CVaR historique périodique (perte positive)
    solver: str = ""
    checks: list[Check] = field(default_factory=list)
    messages: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)   # causes d'irréalisabilité

    @property
    def is_optimal(self) -> bool:
        return self.status.is_optimal

    @property
    def holdings(self) -> pd.Series:
        if self.weights is None:
            return pd.Series(dtype=float)
        w = self.weights[self.weights.abs() > HOLDING]
        return w.reindex(w.abs().sort_values(ascending=False).index)


def clean_weights(w: np.ndarray) -> np.ndarray:
    out = np.where(np.abs(w) < ZERO, 0.0, w)
    return out


def verify(weights: pd.Series, cons: PortfolioConstraints, mu: pd.Series,
           cov: pd.DataFrame) -> list[Check]:
    """Contrôle indépendant de chaque contrainte sur la solution."""
    syms: Sequence[str] = list(weights.index)
    w = weights.to_numpy(dtype=float)
    checks: list[Check] = []
    s = float(w.sum())
    checks.append(Check("Somme des pondérations = 100 %", abs(s - 1) <= TOL,
                        f"somme = {s * 100:.6f} %".replace(".", ",")))
    ub = cons.upper_bounds(syms)
    lb = cons.lower_bounds(syms)
    over = [syms[i] for i in range(len(w)) if w[i] > ub[i] + TOL]
    under = [syms[i] for i in range(len(w)) if w[i] < lb[i] - TOL]
    checks.append(Check("Pondération maximale par titre", not over,
                        "respectée" if not over else "dépassée : " + ", ".join(over)))
    if cons.long_only:
        checks.append(Check("Aucune position courte", not under,
                            "respecté" if not under else "positions courtes : "
                            + ", ".join(under)))
    else:
        gross = float(np.abs(w).sum())
        checks.append(Check("Exposition brute maximale", gross <= cons.max_gross_exposure + TOL,
                            f"Σ|w| = {gross:.4f} (max {cons.max_gross_exposure:.4f})"))
    held = np.abs(w) > ZERO
    if cons.min_weight > 0:
        small = [syms[i] for i in range(len(w)) if held[i] and abs(w[i]) < cons.min_weight - TOL]
        checks.append(Check("Pondération minimale des titres détenus", not small,
                            "respectée" if not small else "trop faibles : " + ", ".join(small)))
    n_held = int(held.sum())
    if cons.min_assets is not None:
        checks.append(Check("Nombre minimal de titres", n_held >= cons.min_assets,
                            f"{n_held} titres (min {cons.min_assets})"))
    if cons.max_assets is not None:
        checks.append(Check("Nombre maximal de titres", n_held <= cons.max_assets,
                            f"{n_held} titres (max {cons.max_assets})"))
    if cons.sector_max is not None:
        bad = []
        for sec, idx in cons.sector_groups(syms).items():
            tot = float(w[idx].sum())
            if tot > cons.sector_max + TOL:
                bad.append(f"{sec} {tot:.1%}")
        checks.append(Check("Pondération maximale par secteur", not bad,
                            "respectée" if not bad else "dépassée : " + ", ".join(bad)))
    m = mu.reindex(list(syms)).to_numpy(dtype=float)
    c = cov.reindex(index=list(syms), columns=list(syms)).to_numpy(dtype=float)
    if cons.target_return is not None:
        r = float(m @ w)
        checks.append(Check("Rendement cible atteint", r >= cons.target_return - TOL,
                            f"{r:.4%} (cible {cons.target_return:.4%})"))
    if cons.max_volatility is not None:
        v = float(np.sqrt(max(w @ c @ w, 0.0)))
        checks.append(Check("Volatilité maximale respectée", v <= cons.max_volatility + 1e-5,
                            f"{v:.4%} (max {cons.max_volatility:.4%})"))
    return checks
