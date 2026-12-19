"""Phase 5 — optimiseur comparé à des solutions de référence (formules fermées, énumération)."""

from __future__ import annotations

import itertools
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from acpo.core.enums import SolverStatus
from acpo.optim import engine
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method, OptimizationInput, optimize

SYMS = ["A", "B", "C", "D"]
MU = pd.Series([0.08, 0.12, 0.15, 0.10], index=SYMS)
VOL = np.array([0.15, 0.20, 0.30, 0.18])
CORR = np.array([[1.0, 0.3, 0.2, 0.4],
                 [0.3, 1.0, 0.5, 0.3],
                 [0.2, 0.5, 1.0, 0.25],
                 [0.4, 0.3, 0.25, 1.0]])
COV = pd.DataFrame(np.outer(VOL, VOL) * CORR, index=SYMS, columns=SYMS)
RF = 0.03
FREE = PortfolioConstraints(min_weight=0.0, max_weight=1.0, long_only=False,
                            allow_leverage=True, max_gross_exposure=50.0)
LONG = PortfolioConstraints()


def inp(rf: float | None = RF, scenarios: pd.DataFrame | None = None) -> OptimizationInput:
    return OptimizationInput(MU, COV, 52, rf, scenarios)


def test_min_variance_closed_form() -> None:
    s_inv = np.linalg.inv(COV.to_numpy())
    ref = s_inv @ np.ones(4) / (np.ones(4) @ s_inv @ np.ones(4))
    res = optimize(inp(), Method.MIN_VARIANCE, FREE)
    assert res.status is SolverStatus.OPTIMAL
    assert np.allclose(res.weights.to_numpy(), ref, atol=1e-5)  # type: ignore[union-attr]


def test_tangency_closed_form() -> None:
    s_inv = np.linalg.inv(COV.to_numpy())
    raw = s_inv @ (MU.to_numpy() - RF)
    ref = raw / raw.sum()
    res = optimize(inp(), Method.MAX_SHARPE, FREE)
    assert res.status is SolverStatus.OPTIMAL
    assert np.allclose(res.weights.to_numpy(), ref, atol=1e-5)  # type: ignore[union-attr]
    vol = np.sqrt(ref @ COV.to_numpy() @ ref)
    assert res.sharpe == pytest.approx((MU.to_numpy() @ ref - RF) / vol, rel=1e-6)


def test_target_return_kkt_solution() -> None:
    target = 0.13
    s = COV.to_numpy()
    m = MU.to_numpy()
    kkt = np.zeros((6, 6))
    kkt[:4, :4] = 2 * s
    kkt[:4, 4] = kkt[4, :4] = m
    kkt[:4, 5] = kkt[5, :4] = 1.0
    sol = np.linalg.solve(kkt, np.r_[np.zeros(4), target, 1.0])
    res = optimize(inp(), Method.TARGET_RETURN, replace(FREE, target_return=target))
    assert res.status is SolverStatus.OPTIMAL
    assert np.allclose(res.weights.to_numpy(), sol[:4], atol=1e-5)  # type: ignore[union-attr]


def test_long_only_min_variance_verified_and_crosschecked() -> None:
    res = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, max_weight=0.4))
    assert res.status is SolverStatus.OPTIMAL and res.is_optimal
    w = res.weights.to_numpy()  # type: ignore[union-attr]
    assert w.sum() == pytest.approx(1.0) and (w >= 0).all() and (w <= 0.4 + 1e-6).all()
    names = [c.name for c in res.checks]
    assert "Contrôle SciPy (SLSQP)" in names and all(c.ok for c in res.checks)


def test_sector_cap() -> None:
    cons = replace(LONG, sector_max=0.5, sectors={"A": "S1", "D": "S1", "B": "S2", "C": "S3"})
    res = optimize(inp(), Method.MIN_VARIANCE, cons)
    assert res.is_optimal
    assert res.weights["A"] + res.weights["D"] <= 0.5 + 1e-6  # type: ignore[index]


def _brute_min_var(k: int, min_w: float = 0.0) -> float:
    from scipy.optimize import minimize

    best = np.inf
    for combo in itertools.combinations(range(4), k):
        sub = COV.to_numpy()[np.ix_(combo, combo)]
        r = minimize(lambda x, s=sub: x @ s @ x, np.full(k, 1 / k), method="SLSQP",
                     bounds=[(min_w, 1)] * k,
                     constraints=[{"type": "eq", "fun": lambda x: x.sum() - 1}],
                     options={"ftol": 1e-15})
        best = min(best, float(r.fun))
    return best


@pytest.mark.skipif("SCIP" not in engine._installed(), reason="SCIP non installé")
def test_cardinality_matches_enumeration() -> None:
    res = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, max_assets=2))
    assert res.is_optimal and len(res.holdings) <= 2
    w = res.weights.to_numpy()  # type: ignore[union-attr]
    assert w @ COV.to_numpy() @ w == pytest.approx(_brute_min_var(2), rel=1e-5)


@pytest.mark.skipif("SCIP" not in engine._installed(), reason="SCIP non installé")
def test_min_weight_semicontinuous() -> None:
    res = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, min_weight=0.3))
    assert res.is_optimal
    assert (res.holdings >= 0.3 - 1e-6).all()


def test_heuristic_without_integer_solver(monkeypatch: pytest.MonkeyPatch) -> None:
    real = engine._installed()
    monkeypatch.setattr(engine, "_installed", lambda: real - {"SCIP"})
    res = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, max_assets=2))
    assert res.status is SolverStatus.HEURISTIC and not res.is_optimal
    assert len(res.holdings) <= 2 and all(c.ok for c in res.checks)


@pytest.mark.skipif("SCIP" not in engine._installed(), reason="SCIP non installé")
def test_integer_sharpe_is_flagged_heuristic() -> None:
    res = optimize(inp(), Method.MAX_SHARPE, replace(LONG, max_assets=2))
    assert res.status is SolverStatus.HEURISTIC
    assert any("grille" in m for m in res.messages)


def test_max_return_under_volatility() -> None:
    cons = replace(LONG, max_volatility=0.16)
    res = optimize(inp(), Method.MAX_RETURN, cons)
    assert res.is_optimal
    assert res.volatility == pytest.approx(0.16, abs=1e-5)   # contrainte saturée
    # Aucun portefeuille long-only de volatilité 16 % n'a un meilleur rendement.
    tgt = optimize(inp(), Method.TARGET_RETURN,
                   replace(LONG, target_return=res.expected_return + 0.002))  # type: ignore[operator]
    assert tgt.volatility > 0.16  # type: ignore[operator]


def test_cvar_matches_grid_search() -> None:
    rng = np.random.default_rng(4)
    scen = pd.DataFrame(rng.standard_t(4, size=(400, 2)) * [0.02, 0.035] + [0.001, 0.002],
                        columns=["A", "B"])
    i2 = OptimizationInput(MU[["A", "B"]], COV.loc[["A", "B"], ["A", "B"]], 52, RF, scen)
    res = optimize(i2, Method.MIN_CVAR, LONG, cvar_level=0.95)
    assert res.is_optimal

    def cvar(w: float) -> float:   # moyenne des 20 plus fortes pertes (5 % de 400)
        p = scen.to_numpy() @ np.array([w, 1 - w])
        return float(-np.sort(p)[:20].mean())

    grid = min(cvar(x) for x in np.linspace(0, 1, 2001))
    assert res.cvar == pytest.approx(grid, rel=1e-4)
    assert res.cvar <= grid + 1e-12


def test_infeasible_explanations() -> None:
    r = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, max_weight=0.2))
    assert r.status is SolverStatus.INFEASIBLE and r.weights is None
    assert any("80,00 %" in x for x in r.reasons)
    r = optimize(inp(), Method.TARGET_RETURN, replace(LONG, target_return=0.20))
    assert any("rendement espéré maximal" in x and "15,00 %" in x for x in r.reasons)
    r = optimize(inp(), Method.MAX_RETURN, replace(LONG, max_volatility=0.05))
    assert any("volatilité minimale atteignable" in x for x in r.reasons)
    r = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, long_only=False))
    assert any("effet de levier" in x for x in r.reasons)
    r = optimize(inp(rf=None), Method.MAX_SHARPE, LONG)
    assert any("taux sans risque" in x for x in r.reasons)
    r = optimize(inp(rf=0.5), Method.MAX_SHARPE, LONG)
    assert any("supérieur au taux sans risque" in x for x in r.reasons)
    r = optimize(inp(), Method.MIN_VARIANCE, replace(LONG, min_assets=3, max_assets=2))
    assert any("supérieur au nombre maximal" in x for x in r.reasons)
    r = optimize(inp(), Method.MIN_VARIANCE,
                 replace(LONG, sector_max=0.2, sectors=dict.fromkeys(SYMS, "S1")))
    assert any("plafonds sectoriels" in x for x in r.reasons)
    r = optimize(inp(), Method.MIN_VARIANCE,
                 replace(LONG, asset_caps={"A": 0.1, "B": 0.1, "C": 0.1, "D": 0.1}))
    assert any("liquidité" in x for x in r.reasons)


def test_never_optimal_when_checks_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    from acpo.optim.result import Check

    monkeypatch.setattr(engine, "verify",
                        lambda *a, **k: [Check("Somme des pondérations = 100 %", False, "x")])
    res = optimize(inp(), Method.MIN_VARIANCE, LONG)
    assert res.status is SolverStatus.CONSTRAINTS_VIOLATED and not res.is_optimal
