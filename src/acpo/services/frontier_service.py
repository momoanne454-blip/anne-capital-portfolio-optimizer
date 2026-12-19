"""Frontière efficiente sur les données de la base, avec portefeuilles à comparer."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from acpo.core.config import Settings
from acpo.core.errors import ACPOError
from acpo.optim.engine import Method, optimize, relax_targets
from acpo.optim.frontier import (
    DEFAULT_POINTS,
    Frontier,
    PortfolioPoint,
    efficient_frontier,
    point_of,
)
from acpo.persistence.db import Database
from acpo.services.optimization_service import OptimizationRequest, PreparedProblem, prepare


@dataclass(frozen=True, slots=True)
class FrontierRequest:
    base: OptimizationRequest = field(default_factory=OptimizationRequest)
    n_points: int = DEFAULT_POINTS
    user_weights: Mapping[str, float] | None = None
    user_label: str = "Mon portefeuille"
    with_equal_weight: bool = True
    with_min_cvar: bool = True


@dataclass(slots=True)
class FrontierOutcome:
    request: FrontierRequest
    frontier: Frontier
    problem: PreparedProblem
    user: PortfolioPoint | None
    comparisons: list[PortfolioPoint]
    warnings: list[str] = field(default_factory=list)

    def gap_to_frontier(self, p: PortfolioPoint) -> float | None:
        """Volatilité excédentaire de ``p`` par rapport à la frontière, à rendement égal."""
        v = self.frontier.volatility_at(p.expected_return)
        return None if v is None else p.volatility - v


def run_frontier(db: Database, settings: Settings, req: FrontierRequest) -> FrontierOutcome:
    if req.base.method is Method.BLACK_LITTERMAN:
        raise ACPOError("La frontière est tracée avec les rendements historiques ; "
                        "Black-Litterman n'est pas pris en charge ici.")
    prob = prepare(db, settings, replace(req.base, method=Method.MIN_VARIANCE))
    inp = prob.inp
    fr = efficient_frontier(inp, prob.constraints, req.n_points)
    warnings = list(prob.warnings)
    user: PortfolioPoint | None = None
    if req.user_weights:
        try:
            user = point_of(req.user_label, req.user_weights, inp, "utilisateur")
        except ValueError as exc:
            warnings.append(f"Portefeuille de l'utilisateur non placé : {exc}")
    comps: list[PortfolioPoint] = []
    if req.with_equal_weight:
        n = len(inp.symbols)
        comps.append(point_of("Équipondéré", {s: 1 / n for s in inp.symbols}, inp))
    if req.with_min_cvar and inp.scenarios is not None:
        res = optimize(inp, Method.MIN_CVAR, relax_targets(prob.constraints),
                       cvar_level=req.base.cvar_level)
        if res.is_optimal and res.weights is not None:
            w = {str(k): float(v) for k, v in res.holdings.items()}
            comps.append(point_of("CVaR minimale", w, inp))
        else:
            warnings.append(f"CVaR minimale non affichée : {res.status.label}.")
    return FrontierOutcome(req, fr, prob, user, comps, warnings)
