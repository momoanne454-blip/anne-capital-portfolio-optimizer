"""Phase 9 — portefeuilles suivis : base, service et vue."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from acpo.core.config import Settings, SettingsStore, TransactionCosts
from acpo.core.enums import DataMode, ValidationStatus
from acpo.core.errors import ACPOError
from acpo.core.models import Dividend
from acpo.persistence.repositories import DividendRepository, PortfolioRepository
from acpo.portfolio.ledger import Transaction, TxnKind
from acpo.services.demo_data import generate_demo_data
from acpo.services.portfolio_service import (
    last_prices,
    plan_rebalance,
    simulate_contributions,
    snapshot,
)

TODAY = date(2026, 12, 18)


def _ctx(tmp_path: Path):  # type: ignore[no-untyped-def]
    from acpo.core.paths import AppPaths
    from acpo.services.app_context import AppContext

    paths = AppPaths(tmp_path / "home").ensure()
    SettingsStore(paths.settings_file).save(replace(Settings(), data_mode=DataMode.DEMO))
    ctx = AppContext.create(paths)
    ctx.today = TODAY
    generate_demo_data(ctx.db, end=TODAY)
    return ctx


def test_repository_service_dividends_rebalance(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path)
    db = ctx.db
    repo = PortfolioRepository(db)
    pid = repo.create("Démo PEA")
    with pytest.raises(ACPOError, match="existe déjà"):
        repo.create("Démo PEA")
    d0 = date(2025, 1, 6)
    p0 = last_prices(db, ["DMBNK", "DMTEL"], d0)
    repo.add(pid, Transaction(d0, TxnKind.DEPOSIT, amount=20_000_000))
    repo.add(pid, Transaction(d0, TxnKind.BUY, "DMBNK", 1000, p0["DMBNK"][0], fees=5000))
    repo.add(pid, Transaction(d0, TxnKind.BUY, "DMTEL", 500, p0["DMTEL"][0], fees=3000))
    with pytest.raises(ACPOError, match="refusée"):
        repo.add(pid, Transaction(d0, TxnKind.SELL, "DMTEL", 600, 1000))
    tx = repo.transactions(pid)
    with pytest.raises(ACPOError, match="incohérent"):
        repo.remove(pid, tx[0].txn_id or 0)                 # le dépôt finance les achats
    DividendRepository(db).upsert_many([Dividend("DMBNK", date(2025, 6, 2), 300.0, "demo",
                                                 net_amount=270.0,
                                                 payment_date=date(2025, 6, 20),
                                                 status=ValidationStatus.VALIDATED)])
    sn = snapshot(db, pid, TODAY)
    assert sn.valuation.total > 0 and len(sn.valuation.lines) == 2
    assert sn.performance.twr_total is not None and sn.performance.irr_annual is not None
    assert len(sn.dividends) == 1 and not sn.dividends[0].recorded
    assert sn.dividends[0].amount == pytest.approx(1000 * 270)
    d = sn.dividends[0]
    repo.add(pid, Transaction(d.pay_date, TxnKind.DIVIDEND, d.symbol, amount=d.amount,
                              note=d.note))
    sn = snapshot(db, pid, TODAY)
    assert sn.dividends[0].recorded and sn.state.dividends == pytest.approx(270_000)
    repo.set_target(pid, {"DMBNK": 2, "DMAGR": 2}, "test")
    assert repo.get(pid).target == {"DMBNK": 0.5, "DMAGR": 0.5}
    sn = snapshot(db, pid, TODAY)
    plan = plan_rebalance(sn, replace(Settings(), costs=TransactionCosts(brokerage_rate=0.01)))
    o = plan.orders
    assert o.loc["DMTEL", "ordre"] == -500 and o.loc["DMAGR", "ordre"] > 0
    assert plan.cash_after >= 0
    res, notes = simulate_contributions(db, Settings(), {"DMBNK": 0.5, "DMAGR": 0.5},
                                        1_000_000, 100_000, 1, 0.05,
                                        start=TODAY - timedelta(days=400))
    assert len(res) == 3 and any("Période simulée" in n for n in notes)
    repo.delete(pid)
    assert repo.all() == []


def test_portfolios_view(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtCore import QDate

    from acpo.ui.views.portfolios import PortfoliosView

    ctx = _ctx(tmp_path)
    pid = PortfolioRepository(ctx.db).create("Test")
    v = PortfoliosView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    assert v.pick.count() == 1 and v.pid() == pid
    v.t_date.setDate(QDate(2025, 3, 3))
    v.t_kind.setCurrentIndex(v.t_kind.findData("depot"))
    v.t_amount.setValue(5_000_000)
    v.add_txn()
    v.t_kind.setCurrentIndex(v.t_kind.findData("achat"))
    v.t_sym.setCurrentText("DMAGR")
    v.t_qty.setValue(100)
    v._fill_price()
    assert v.t_price.value() > 0
    v.add_txn()
    assert v.txns.rowCount() == 2 and v.positions.rowCount() == 1
    assert v.snap is not None and v.snap.state.positions["DMAGR"].quantity == 100
    ctx.last_weights = {"DMAGR": 0.6, "DMBNK": 0.4}
    ctx.last_weights_label = "Test"
    v.set_target()
    assert v.positions.rowCount() == 2
    v.plan()
    assert v.orders.rowCount() == 2
    v.s_per.setValue(100_000)
    v.simulate()
    assert v.sim.rowCount() == 3


def test_dashboard_risk_summary_requires_history_and_rf(tmp_path):
    from types import SimpleNamespace

    import pandas as pd

    from acpo.core.config import Settings
    from acpo.services import portfolio_service as ps

    idx = pd.bdate_range("2025-01-01", periods=120)
    twr = pd.Series(1.0 + 0.001 * pd.Series(range(120)).to_numpy() % 0.05, index=idx)
    hist = SimpleNamespace(twr=twr)
    snap = SimpleNamespace(history=hist)
    r = ps.risk_summary(snap, Settings())  # type: ignore[arg-type]
    rets = twr.pct_change().dropna()
    ppy = len(rets) / ((idx[-1] - idx[0]).days / 365.25)
    assert r.volatility == pytest.approx(rets.std(ddof=1) * ppy ** 0.5)
    assert r.var95 == pytest.approx(-rets.quantile(0.05))
    assert r.sharpe is None and "non documenté" in r.note
    short = ps.risk_summary(SimpleNamespace(history=SimpleNamespace(twr=twr[:10])),  # type: ignore[arg-type]
                            Settings())
    assert short.volatility is None and "trop court" in short.note
