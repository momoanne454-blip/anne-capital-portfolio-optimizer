"""Phase 6 — chaîne complète : base de démonstration → risques, stress, Monte Carlo."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from acpo.core.config import Settings
from acpo.core.enums import DataMode
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.risk.montecarlo import MCConfig, MCModel
from acpo.services.demo_data import generate_demo_data
from acpo.services.risk_service import RiskRequest, run_montecarlo, run_risk

W = {"DMBNK": 0.3, "DMTEL": 0.3, "DMIND": 0.2, "DMASS": 0.2}


@pytest.fixture
def demo(tmp_path: Path) -> Database:
    d = Database.open(tmp_path / "demo.sqlite", DataMode.DEMO)
    generate_demo_data(d, end=date(2026, 12, 18))
    return d


def test_risk_dashboard(demo: Database) -> None:
    req = RiskRequest(W, capital=100_000_000, participation=0.1, max_liquidation_days=5,
                      uniform_shocks=(-0.1, -0.2), market_shock=-0.15,
                      sector_shocks={"Services financiers": -0.25})
    out = run_risk(demo, Settings(), req)
    rep = out.report
    assert rep.contributions["part_risque"].sum() == pytest.approx(1.0)
    assert len(rep.levels) == 2 and rep.levels[1].var_hist >= rep.levels[0].var_hist
    names = [s.name for s in out.stresses]
    assert any("Baisse générale de 20" in n for n in names)
    assert any("bêtas" in n for n in names) and any("Pire période" in n for n in names)
    fin = next(s for s in out.stresses if "Services financiers" in s.name)
    assert fin.portfolio_return == pytest.approx(-0.25 * 0.5)    # DMBNK + DMASS
    assert all(b is not None for b in out.betas.values())
    assert out.liquidity is not None and "jours_liquidation" in out.liquidity
    assert out.correlation["volatilite"].is_monotonic_increasing


def test_invalid_portfolios(demo: Database) -> None:
    with pytest.raises(ACPOError, match="100 %"):
        run_risk(demo, Settings(), RiskRequest({"DMBNK": 0.5}))
    with pytest.raises(ACPOError, match="vide"):
        run_risk(demo, Settings(), RiskRequest({}))
    with pytest.raises(ACPOError, match="Historique insuffisant"):
        run_risk(demo, Settings(), RiskRequest({"DMBNK": 0.5, "INCONNU": 0.5}))


def test_single_asset_portfolio(demo: Database) -> None:
    out = run_risk(demo, Settings(), RiskRequest({"DMTEL": 1.0}))
    assert out.report.effective_n == pytest.approx(1.0)


def test_montecarlo_service(demo: Database) -> None:
    res = run_montecarlo(demo, Settings(), W, MCConfig(MCModel.BLOCK, horizon=26, n_paths=2000,
                                                       seed=1))
    assert res.fan.shape[0] == 27 and res.n_hist > 100
    again = run_montecarlo(demo, Settings(), W, MCConfig(MCModel.BLOCK, horizon=26,
                                                         n_paths=2000, seed=1))
    assert res.var95 == again.var95


def _ctx(tmp_path: Path):  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from acpo.core.config import SettingsStore
    from acpo.core.paths import AppPaths
    from acpo.services.app_context import AppContext

    paths = AppPaths(tmp_path / "home").ensure()
    SettingsStore(paths.settings_file).save(replace(Settings(), data_mode=DataMode.DEMO))
    ctx = AppContext.create(paths)
    generate_demo_data(ctx.db, end=date(2026, 12, 18))
    return ctx


def test_risk_view(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.ui.views.risk import RiskView, parse_shocks

    assert parse_shocks("-10 ; -2,5 %") == pytest.approx((-0.1, -0.025))
    assert parse_shocks("") == ()
    with pytest.raises(ValueError, match="illisible"):
        parse_shocks("-10 ; x")
    ctx = _ctx(tmp_path)
    ctx.last_weights = W
    ctx.last_weights_label = "Variance minimale"
    v = RiskView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    assert "8 titre(s)" in v.status.text() and v.editor.last_btn.isEnabled()
    v.editor.load_last()
    assert v.editor.raw_weights() == pytest.approx(W)
    assert "100,00 %" in v.editor.sum_label.text()
    v.liq_on.setChecked(True)
    v.mkt_on.setChecked(True)
    v.sec_on.setChecked(True)
    req = v.build_request()
    assert req.participation == pytest.approx(0.1) and req.market_shock == pytest.approx(-0.2)
    assert len(req.sector_shocks) == 1 and req.uniform_shocks == pytest.approx((-.1, -.2, -.3))
    v.show_outcome(run_risk(ctx.db, ctx.settings, req))
    assert v.contrib.rowCount() == 4 and v.liq.rowCount() == 4
    assert v.var_table.rowCount() == 4                  # 95/99 % × (1 période, horizon)
    assert v.stress.rowCount() >= 6 and v.corr.rowCount() == 5
    assert "constantes" in v.notes.text()
    v.editor.equal_weight()
    assert v.editor.raw_weights() == pytest.approx({s: 0.25 for s in W})
    v.editor.table.item(0, 2).setText("abc")
    with pytest.raises(ValueError, match="illisible"):
        v.editor.raw_weights()


def test_montecarlo_view(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.ui.views.montecarlo import MonteCarloView

    ctx = _ctx(tmp_path)
    v = MonteCarloView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    v.editor.equal_weight()
    assert len(v.editor.raw_weights()) == 8
    assert not v.block.isEnabled()
    v.model.setCurrentIndex(1)                          # blocs
    assert v.block.isEnabled() and "Blocs" in v.hyp.text()
    res = run_montecarlo(ctx.db, ctx.settings, v.editor.raw_weights(),
                         MCConfig(MCModel.BLOCK, horizon=52, n_paths=1000, seed=3))
    v.show_result(res, 10_000_000)
    assert v.stats.rowCount() >= 14 and "FCFA" in v.k_cvar95._note.text()


def test_editor_keeps_exact_weights(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.ui.widgets.portfolio_editor import PortfolioEditor

    ctx = _ctx(tmp_path)
    ed = PortfolioEditor(ctx)
    qtbot.addWidget(ed)
    ed.refresh()
    w = {s: 1 / 7 for s in ed.symbols()[:7]}           # 14,285714… % affiché 14,29 %
    ed.set_weights(w, "test")
    assert sum(ed.raw_weights().values()) == pytest.approx(1.0, abs=1e-12)
    ed.table.item(0, 2).setText("20")                  # saisie manuelle : valeur tapée
    assert ed.raw_weights()[ed.symbols()[0]] == pytest.approx(0.2)


def test_frontier_service_and_view(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from acpo.core.config import RiskFreeRate
    from acpo.services.frontier_service import FrontierRequest, run_frontier
    from acpo.ui.views.frontier import FrontierView

    ctx = _ctx(tmp_path)
    ctx.settings = replace(ctx.settings, risk_free=RiskFreeRate(0.04, date(2026, 12, 1),
                                                                "Taux fictif de test"))
    v = FrontierView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    v.editor.equal_weight()
    v.points.setValue(10)
    req = v.build_request()
    assert req.user_weights and req.n_points == 10
    out = run_frontier(ctx.db, ctx.settings, req)
    assert len(out.frontier.efficient) == 10 and out.user is not None
    gap = out.gap_to_frontier(out.user)
    assert gap is None or gap >= -1e-6
    assert [p.label for p in out.comparisons][:1] == ["Équipondéré"]
    v.show_outcome(out)
    assert v.table.rowCount() == 10 and v.marks.rowCount() >= 3
    assert v.use_btn.isEnabled()                       # Sharpe maximal affiché d'office
    v.select(0)
    assert v.selected == 0 and v.comp.rowCount() >= 1
    v._row_clicked(9, 0)
    assert v.selected == 9
    v._use()
    assert ctx.last_weights and "Frontière" in ctx.last_weights_label
    bad = run_frontier(ctx.db, ctx.settings, FrontierRequest(req.base, 5, {"INCONNU": 1.0}))
    assert bad.user is None and any("non placé" in w for w in bad.warnings)


def test_backtest_service_and_view(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from acpo.core.config import RiskFreeRate, TransactionCosts
    from acpo.services.backtest_service import run_backtest_service
    from acpo.ui.views.backtest import BacktestView

    ctx = _ctx(tmp_path)
    ctx.settings = replace(ctx.settings,
                           risk_free=RiskFreeRate(0.04, date(2026, 12, 1), "Taux fictif"),
                           costs=TransactionCosts(brokerage_rate=0.006, source="Barème fictif"))
    v = BacktestView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    req = v.build_request()
    out = run_backtest_service(ctx.db, ctx.settings, req)
    names = [r.strategy.value for r in out.result.results]
    assert len(names) == 4 and "Indice BRVM-C" in out.metrics.index
    assert out.result.config.cost_rate == pytest.approx(0.006)
    assert all(r.costs > 0 for r in out.result.results)
    v.show_outcome(out)
    assert v.table.rowCount() == 5 and v.pick.count() == 4
    for b in v.checks.values():
        b.setChecked(False)
    with pytest.raises(ValueError, match="au moins une"):
        v.build_request()
