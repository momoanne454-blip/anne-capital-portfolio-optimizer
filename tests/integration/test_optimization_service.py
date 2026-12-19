"""Phase 5 — chaîne complète : base de démonstration → optimisation → allocation."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from acpo.core.config import RiskFreeRate, Settings, TransactionCosts
from acpo.core.enums import DataMode, SolverStatus
from acpo.core.errors import ACPOError
from acpo.optim.black_litterman import BLParameters, View
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method
from acpo.persistence.db import Database
from acpo.services.demo_data import generate_demo_data
from acpo.services.optimization_service import (
    LiquidityRule,
    OptimizationRequest,
    compare_methods,
    latest_market_caps,
    run_optimization,
)

SETTINGS = Settings(risk_free=RiskFreeRate(0.04, date(2026, 12, 1), "Taux fictif de test"),
                    costs=TransactionCosts(brokerage_rate=0.006, source="Barème de test"))


@pytest.fixture
def demo(tmp_path: Path) -> Database:
    d = Database.open(tmp_path / "demo.sqlite", DataMode.DEMO)
    generate_demo_data(d, end=date(2026, 12, 18))
    return d


def test_min_variance_with_allocation(demo: Database) -> None:
    req = OptimizationRequest(Method.MIN_VARIANCE, 10_000_000,
                              PortfolioConstraints(max_weight=0.3, sector_max=0.4))
    rep = run_optimization(demo, SETTINGS, req)
    assert rep.result.status is SolverStatus.OPTIMAL
    assert all(c.ok for c in rep.result.checks)
    a = rep.allocation
    assert a is not None and a.fees is not None
    assert a.invested + a.fees <= 10_000_000
    assert set(a.lines.index) == set(rep.result.holdings.index)
    assert any("Ledoit-Wolf" in b for b in rep.problem.basis)


def test_max_sharpe_and_liquidity_caps(demo: Database) -> None:
    liq = LiquidityRule(participation_rate=0.1, liquidation_days=5)
    req = OptimizationRequest(Method.MAX_SHARPE, 50_000_000, PortfolioConstraints(),
                              liquidity=liq)
    rep = run_optimization(demo, SETTINGS, req)
    caps = rep.problem.constraints.asset_caps
    assert caps and all(v > 0 for v in caps.values())
    if rep.result.weights is not None:
        for s, w in rep.result.weights.items():
            assert w <= caps.get(str(s), 1.0) + 1e-6
    else:
        assert any("liquidité" in r for r in rep.result.reasons)


def test_liquidity_filter_can_exclude_everything(demo: Database) -> None:
    req = OptimizationRequest(liquidity=LiquidityRule(min_trading_ratio=1.01))
    with pytest.raises(ACPOError, match="Moins de deux titres"):
        run_optimization(demo, SETTINGS, req)


def test_compare_methods_same_inputs(demo: Database) -> None:
    req = OptimizationRequest(constraints=PortfolioConstraints(target_return=0.15,
                                                               max_volatility=0.2))
    results, prob = compare_methods(demo, SETTINGS, req)
    assert len(results) == 5
    partial, prob2 = compare_methods(demo, SETTINGS, OptimizationRequest())
    assert len(partial) == 3   # rendement cible et volatilité max. non renseignés : écartées
    assert sum("non comparée" in w for w in prob2.warnings) == 2
    by = {r.method: r for r in results}
    mv = by[Method.MIN_VARIANCE.value]
    ms = by[Method.MAX_SHARPE.value]
    assert mv.volatility is not None and ms.sharpe is not None
    assert mv.volatility <= min(r.volatility for r in results if r.volatility) + 1e-9
    assert ms.sharpe >= max(r.sharpe for r in results if r.sharpe is not None) - 1e-6
    assert by[Method.MIN_CVAR.value].cvar <= min(r.cvar for r in results if r.cvar) + 1e-9
    assert len(prob.inp.symbols) == 8


def test_black_litterman_refuses_without_caps(demo: Database) -> None:
    caps, d, _src = latest_market_caps(demo, ["DMBNK"])
    assert caps == {} and d is None
    bl = BLParameters(0.05, "He & Litterman (1999)", 2.5, "Test", {}, None, "",
                      (View({"DMBNK": 1.0}, 0.2),))
    with pytest.raises(ACPOError, match="Capitalisations"):
        run_optimization(demo, SETTINGS, OptimizationRequest(Method.BLACK_LITTERMAN, bl=bl))


def test_black_litterman_with_documented_inputs(demo: Database) -> None:
    syms = ["DMBNK", "DMTEL", "DMAGR", "DMENR", "DMIND", "DMDIS", "DMSRV", "DMASS"]
    caps = {s: 1e11 * (i + 1) for i, s in enumerate(syms)}
    bl = BLParameters(0.05, "He & Litterman (1999)", 2.5, "Hypothèse de test", caps,
                      date(2026, 12, 18), "Capitalisations fictives (démo)",
                      (View({"DMTEL": 1.0}, 0.25, 0.6, "Télécom"),))
    rep = run_optimization(demo, SETTINGS, OptimizationRequest(Method.BLACK_LITTERMAN, bl=bl))
    assert rep.problem.bl is not None
    assert rep.result.weights is not None
    assert rep.result.status in (SolverStatus.OPTIMAL, SolverStatus.OPTIMAL_INACCURATE)
    assert any("Black-Litterman" in b for b in rep.problem.basis)


def test_infeasible_is_explained(demo: Database) -> None:
    req = OptimizationRequest(constraints=replace(PortfolioConstraints(), max_weight=0.1))
    rep = run_optimization(demo, SETTINGS, req)
    assert rep.result.status is SolverStatus.INFEASIBLE and rep.allocation is None
    assert rep.result.reasons


@pytest.mark.gui
def test_optimization_view_end_to_end(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.core.config import SettingsStore
    from acpo.core.paths import AppPaths
    from acpo.services.app_context import AppContext
    from acpo.ui.views.optimization import OptimizationView

    paths = AppPaths(tmp_path / "home").ensure()
    SettingsStore(paths.settings_file).save(replace(SETTINGS, data_mode=DataMode.DEMO))
    ctx = AppContext.create(paths)
    generate_demo_data(ctx.db, end=date(2026, 12, 18))
    v = OptimizationView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    assert "8 titre(s)" in v.status.text()
    v.method.setCurrentIndex(2)
    v.sec_on.setChecked(True)
    v.nmax_on.setChecked(True)
    v.nmax.setValue(5)
    req = v.build_request()
    assert req.method is Method.MAX_SHARPE and req.constraints.max_assets == 5
    assert req.constraints.sector_max == pytest.approx(0.4)
    rep = run_optimization(ctx.db, ctx.settings, req)
    v.show_report(rep)
    assert v.alloc.rowCount() == len(rep.result.holdings) <= 5
    assert v.checks.rowCount() == len(rep.result.checks)
    assert "heuristique" in v.verdict.text().lower()   # cardinalité + Sharpe : grille
    v.show_report(run_optimization(ctx.db, ctx.settings,
                                   replace(req, constraints=replace(req.constraints,
                                                                    max_weight=0.05))))
    assert v.verdict.objectName() == "danger" and v.alloc.rowCount() == 0
    v._compared(compare_methods(ctx.db, ctx.settings, req))
    assert v.cmp_metrics.rowCount() == 3
    ctx.close()
