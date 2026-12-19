"""Phase 7 — frontière efficiente comparée à la solution analytique de Merton (1972)."""

from __future__ import annotations

from dataclasses import replace
from itertools import pairwise

import numpy as np
import pytest

from acpo.optim.frontier import efficient_frontier, point_of
from tests.reference.test_optim_reference import COV, FREE, LONG, MU, RF, SYMS, inp


def _merton_variance(r: float) -> float:
    """σ²(R) = (A·R² − 2B·R + C) / D sur la frontière sans contrainte de signe."""
    s_inv = np.linalg.inv(COV.to_numpy())
    one, m = np.ones(len(SYMS)), MU.to_numpy()
    a, b, c = one @ s_inv @ one, one @ s_inv @ m, m @ s_inv @ m
    return float((a * r * r - 2 * b * r + c) / (a * c - b * b))


def test_unconstrained_frontier_matches_closed_form() -> None:
    fr = efficient_frontier(inp(), FREE, n_points=15)
    checked = 0
    for p in fr.efficient:
        assert p.weights is not None and p.volatility is not None
        if p.weights.abs().max() < 0.95:          # aucune borne active : formule exacte
            assert p.volatility ** 2 == pytest.approx(_merton_variance(p.expected_return),
                                                      rel=1e-4)
            checked += 1
    assert checked >= 3


def test_long_only_frontier_properties() -> None:
    fr = efficient_frontier(inp(), LONG, n_points=20)
    eff = fr.efficient
    assert len(eff) == 20 and not fr.rejected
    rets = [p.expected_return for p in eff]
    vols = [p.volatility for p in eff]
    assert rets == sorted(rets) and all(b >= a - 1e-7 for a, b in pairwise(vols))
    assert eff[0].volatility == pytest.approx(fr.min_variance.volatility)
    assert fr.max_return == pytest.approx(float(MU.max()))       # 100 % du titre C
    assert eff[-1].expected_return == pytest.approx(fr.max_return, rel=1e-4)
    for p in eff:
        assert p.weights is not None and p.weights.sum() == pytest.approx(1.0)
        assert (p.weights >= -1e-7).all()
    # Le Sharpe maximal est sur la frontière et domine tous ses points
    ms = fr.max_sharpe
    assert ms is not None and ms.is_optimal and ms.sharpe is not None
    v = fr.volatility_at(ms.expected_return)   # type: ignore[arg-type]
    assert v is not None and ms.volatility == pytest.approx(v, rel=2e-2)
    assert all((p.sharpe or -9) <= ms.sharpe + 1e-6 for p in eff)
    # Matrice des pondérations : une ligne par point efficient
    assert fr.weights_matrix().shape == (20, len(SYMS))


def test_frontier_dominates_any_portfolio() -> None:
    fr = efficient_frontier(inp(), LONG, n_points=25)
    eq = point_of("Équipondéré", {s: 0.25 for s in SYMS}, inp(), "comparaison")
    v = fr.volatility_at(eq.expected_return)
    assert v is not None and v <= eq.volatility + 1e-6
    assert eq.sharpe == pytest.approx((eq.expected_return - RF) / eq.volatility)
    with pytest.raises(ValueError, match="hors de l'univers"):
        point_of("x", {"ZZZ": 1.0}, inp())
    with pytest.raises(ValueError, match="100 %"):
        point_of("x", {"A": 0.5}, inp())


def test_without_risk_free_and_with_targets() -> None:
    fr = efficient_frontier(inp(rf=None), replace(LONG, target_return=0.12), n_points=5)
    assert fr.max_sharpe is None
    assert any("Taux sans risque" in n for n in fr.notes)
    assert any("ignorés" in n for n in fr.notes)
    assert len(fr.efficient) == 5


def test_sector_cap_shrinks_frontier() -> None:
    sec = {"A": "S1", "B": "S2", "C": "S2", "D": "S1"}
    capped = replace(LONG, sector_max=0.6, sectors=sec)
    fr = efficient_frontier(inp(), capped, n_points=8)
    assert fr.max_return is not None and fr.max_return < float(MU.max())
    for p in fr.efficient:
        assert p.weights is not None
        assert p.weights[["B", "C"]].sum() <= 0.6 + 1e-6


def test_integer_constraints_flagged() -> None:
    fr = efficient_frontier(inp(), replace(LONG, max_assets=2), n_points=6)
    assert any("nombres entiers" in n for n in fr.notes)
    for p in fr.efficient:
        assert p.weights is not None and (p.weights > 1e-6).sum() <= 2


def test_bad_grid() -> None:
    with pytest.raises(ValueError):
        efficient_frontier(inp(), LONG, n_points=2)
