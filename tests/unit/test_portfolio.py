"""Phase 9 — journal, PRU, plus-values, TWR/TRI, rééquilibrage, versements périodiques."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from acpo.portfolio.ledger import (
    LedgerError,
    Transaction,
    TxnKind,
    check_new,
    history,
    performance,
    replay,
    valuation,
    xirr,
)
from acpo.portfolio.rebalance import rebalance_orders
from acpo.portfolio.simulation import RebalancePolicy, contribution_dates, simulate

D = date


def journal() -> list[Transaction]:
    return [Transaction(D(2025, 1, 2), TxnKind.DEPOSIT, amount=1_200_000),
            Transaction(D(2025, 1, 3), TxnKind.BUY, "AAA", 100, 5000, fees=3000),
            Transaction(D(2025, 2, 3), TxnKind.BUY, "AAA", 100, 6000, fees=3000),
            Transaction(D(2025, 3, 3), TxnKind.SELL, "AAA", 50, 7000, fees=1000),
            Transaction(D(2025, 4, 1), TxnKind.DIVIDEND, "AAA", amount=15_000),
            Transaction(D(2025, 4, 2), TxnKind.FEE, amount=2_000)]


def test_average_cost_and_realized_gain() -> None:
    st = replay(journal())
    pos = st.positions["AAA"]
    assert pos.quantity == 150
    avg = (100 * 5000 + 3000 + 100 * 6000 + 3000) / 200
    assert pos.avg_cost == pytest.approx(avg)
    assert st.realized == pytest.approx(50 * 7000 - 1000 - 50 * avg)
    assert st.cash == pytest.approx(1_200_000 - 503_000 - 603_000 + 349_000 + 15_000 - 2_000)
    assert st.fees == pytest.approx(9_000) and st.dividends == 15_000
    v = valuation(st, {"AAA": (8000.0, D(2025, 4, 30))})
    assert v.market_value == pytest.approx(150 * 8000)
    assert v.unrealized == pytest.approx(150 * 8000 - 150 * avg)
    assert v.total == pytest.approx(v.market_value + st.cash)
    # Identité comptable : gain = réalisé + latent + dividendes − frais isolés
    gain = v.total - st.net_contributions
    assert gain == pytest.approx(st.realized + v.unrealized + st.dividends - 2_000)


def test_rejects_short_and_overdraft() -> None:
    with pytest.raises(LedgerError, match="seulement"):
        check_new(journal(), Transaction(D(2025, 5, 1), TxnKind.SELL, "AAA", 151, 7000))
    with pytest.raises(LedgerError, match="Trésorerie négative"):
        check_new(journal(), Transaction(D(2025, 5, 1), TxnKind.BUY, "BBB", 1000, 9000))
    with pytest.raises(LedgerError):
        Transaction(D(2025, 5, 1), TxnKind.BUY, "AAA", 0, 100)
    with pytest.raises(LedgerError):
        Transaction(D(2025, 5, 1), TxnKind.DEPOSIT)


def test_unpriced_line_valued_at_cost() -> None:
    v = valuation(replay(journal()), {})
    assert v.stale == ["AAA"] and v.unrealized == 0.0


def test_twr_ignores_flows_and_irr() -> None:
    days = pd.bdate_range("2025-01-01", "2025-12-31")
    px = pd.DataFrame({"AAA": np.linspace(100, 120, len(days))}, index=days)
    tx = [Transaction(D(2025, 1, 1), TxnKind.DEPOSIT, amount=10_000),
          Transaction(D(2025, 1, 1), TxnKind.BUY, "AAA", 100, 100),
          Transaction(D(2025, 7, 1), TxnKind.DEPOSIT, amount=50_000)]
    h = history(tx, px, D(2025, 12, 31))
    perf = performance(tx, h)
    # Le TWR ne dépend que de l'évolution du cours, pas du dépôt de juillet (resté liquide)
    exp_twr = (100 * 120 + 50_000) / (100 * 100 + 50_000)
    assert perf.twr_total is not None
    assert perf.twr_total == pytest.approx(
        (100 * float(px.loc["2025-07-01", "AAA"]) / 10_000)
        * ((100 * 120 + 50_000) / (100 * float(px.loc["2025-07-01", "AAA"]) + 50_000)) - 1,
        rel=1e-9)
    assert exp_twr > 1
    assert perf.gain == pytest.approx(100 * 120 + 50_000 - 60_000)
    assert perf.total_return == pytest.approx(perf.gain / 60_000)
    assert perf.irr_annual is not None and perf.flow_effect is not None


def test_xirr_reference() -> None:
    r = xirr([(D(2024, 1, 1), -1000.0), (D(2025, 1, 1), 1100.0)])
    assert r == pytest.approx(1.1 ** (365 / 366) - 1, rel=1e-6)
    assert xirr([(D(2024, 1, 1), -1000.0)]) is None


def test_rebalance_orders_integer_no_overdraft() -> None:
    plan = rebalance_orders({"A": 100, "B": 0}, {"A": 1000.0, "B": 3000.0}, 50_000,
                            {"A": 0.5, "B": 0.5}, fee_rate=0.01)
    o = plan.orders
    assert o.loc["A", "ordre"] == -25 and o.loc["B", "ordre"] > 0
    assert float(o.loc["B", "ordre"]).is_integer() and plan.cash_after >= 0
    assert plan.fees > 0
    full = rebalance_orders({"A": 10}, {"A": 1000.0, "B": 500.0}, 0, {"B": 1.0})
    assert full.orders.loc["A", "ordre"] == -10 and full.orders.loc["B", "ordre"] == 20
    note = rebalance_orders({"A": 10, "C": 5}, {"A": 1000.0}, 0, {"A": 1.0})
    assert any("Sans cours" in n for n in note.notes)


def test_contribution_simulation() -> None:
    days = pd.bdate_range("2023-01-02", "2025-12-31")
    rng = np.random.default_rng(1)
    px = pd.DataFrame(100 * np.cumprod(1 + rng.normal(0.0004, 0.01, (len(days), 2)), axis=0),
                      index=days, columns=["A", "B"])
    dates = contribution_dates(pd.DatetimeIndex(days), 3)
    assert len(dates) == 12 and dates[0] == days[0]
    res = {pol: simulate(px, {"A": 0.6, "B": 0.4}, 1_000_000, 100_000, 3, pol, 0.05, 0.005)
           for pol in RebalancePolicy}
    for r in res.values():
        assert r.invested.iloc[-1] == pytest.approx(1_000_000 + 12 * 100_000)
        assert r.costs > 0
    none = res[RebalancePolicy.NONE]
    exp = (1_000_000 * 0.995 * (0.6 * px["A"].iloc[-1] / px["A"].iloc[0]
                                + 0.4 * px["B"].iloc[-1] / px["B"].iloc[0]))
    lump = simulate(px, {"A": 0.6, "B": 0.4}, 1_000_000, 0, 3, RebalancePolicy.NONE,
                    fee_rate=0.005)
    assert lump.value.iloc[-1] == pytest.approx(exp, rel=1e-9)
    assert res[RebalancePolicy.CALENDAR].trades >= none.trades


def test_history_with_same_day_operations() -> None:
    days = pd.bdate_range("2025-01-01", "2025-03-31")
    px = pd.DataFrame({"AAA": 100.0}, index=days)
    h = history([*journal()[:2], Transaction(D(2025, 1, 3), TxnKind.DEPOSIT, amount=1)],
                px, D(2025, 3, 31))
    assert h.value.index.is_unique
