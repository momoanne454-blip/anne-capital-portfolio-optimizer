"""Phase 8 — backtesting : anticipation, survivance, coûts, reproductibilité."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from acpo.backtest.engine import (
    BacktestConfig,
    Strategy,
    WindowType,
    performance,
    prepare_returns,
    run_backtest,
)
from acpo.core.errors import ACPOError

DATES = pd.date_range("2022-01-07", periods=160, freq="W-FRI")
SYMS = ["A", "B", "C", "D"]


def prices(seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    mu = np.array([0.002, 0.003, 0.001, 0.0025])
    vol = np.array([0.02, 0.035, 0.015, 0.03])
    r = rng.normal(mu, vol, size=(len(DATES), 4))
    return pd.DataFrame(1000 * np.cumprod(1 + r, axis=0), index=DATES, columns=SYMS)


def cfg(**kw: object) -> BacktestConfig:
    base: dict[str, object] = {
        "strategies": [Strategy.BUY_HOLD, Strategy.EQUAL_WEIGHT, Strategy.MIN_VARIANCE,
                       Strategy.MIN_CVAR], "periods_per_year": 52, "window": 52,
        "rebalance_every": 4}
    base.update(kw)
    return BacktestConfig(**base)  # type: ignore[arg-type]


def test_prepare_returns_never_fills_outside_span() -> None:
    p = prices()
    p.loc[DATES[:10], "B"] = np.nan          # introduite plus tard
    p.loc[DATES[100:], "C"] = np.nan         # sortie de la cote
    p.loc[DATES[50], "A"] = np.nan           # séance sans cotation
    r, tradable = prepare_returns(p)
    assert r["B"].iloc[:11].isna().all() and r["C"].iloc[100:].isna().all()
    assert r.loc[DATES[50], "A"] == 0.0 and not tradable.loc[DATES[50], "A"]
    expected = p["A"].iloc[51] / p["A"].iloc[49] - 1         # rattrapage à la cotation
    assert r.loc[DATES[51], "A"] == pytest.approx(expected)


def test_equal_weight_hand_computed() -> None:
    p = prices()
    res = run_backtest(p, cfg(strategies=[Strategy.EQUAL_WEIGHT], rebalance_every=1))
    v = res.results[0].equity
    r = p.pct_change().iloc[53:]
    expected = 10_000_000 * float(np.prod(1 + r.mean(axis=1)))
    assert v.iloc[-1] == pytest.approx(expected, rel=1e-10)
    assert v.index[0] == DATES[52] and res.test_start == DATES[52]


def test_buy_hold_never_rebalances() -> None:
    p = prices()
    res = run_backtest(p, cfg(strategies=[Strategy.BUY_HOLD]))
    bh = res.results[0]
    assert bh.rebalances == 1
    growth = p.iloc[-1] / p.iloc[52]
    assert bh.equity.iloc[-1] == pytest.approx(10_000_000 * float(growth.mean()), rel=1e-10)


def test_no_look_ahead() -> None:
    p = prices()
    base = run_backtest(p, cfg())
    cut = DATES[100]
    q = p.copy()
    q.loc[q.index > cut] *= np.linspace(0.3, 3.0, int((q.index > cut).sum()))[:, None]
    alt = run_backtest(q, cfg())
    for a, b in zip(base.results, alt.results, strict=True):
        wa = a.weights.loc[a.weights.index <= cut]
        wb = b.weights.loc[b.weights.index <= cut]
        pd.testing.assert_frame_equal(wa, wb)
        pd.testing.assert_series_equal(a.equity.loc[:cut], b.equity.loc[:cut])


def test_survivorship_and_listing() -> None:
    p = prices()
    p.loc[DATES[:80], "D"] = np.nan          # introduite en cours de test
    p.loc[DATES[120:], "C"] = np.nan         # radiée
    res = run_backtest(p, cfg(strategies=[Strategy.EQUAL_WEIGHT]))
    w = res.results[0].weights
    assert (w.loc[w.index < DATES[80 + 42], "D"] == 0).all()   # historique insuffisant
    assert (w.loc[w.index >= DATES[120], "C"] == 0).all()
    assert any("vendus au dernier cours" in e.message for e in res.events)
    listed = pd.DataFrame(True, index=DATES, columns=SYMS)
    listed.loc[DATES[60]:, "B"] = False      # radiation selon le référentiel
    r2 = run_backtest(prices(), cfg(strategies=[Strategy.EQUAL_WEIGHT]), listed=listed)
    assert (r2.results[0].weights.loc[DATES[60]:, "B"] == 0).all()


def test_costs_reduce_value_by_turnover() -> None:
    p = prices()
    free = run_backtest(p, cfg(strategies=[Strategy.MIN_VARIANCE]))
    paid = run_backtest(p, cfg(strategies=[Strategy.MIN_VARIANCE], cost_rate=0.01))
    a, b = free.results[0], paid.results[0]
    assert b.costs > 0 and b.equity.iloc[-1] < a.equity.iloc[-1]
    assert b.turnover.iloc[0] == pytest.approx(1.0)            # achat initial
    assert b.costs >= 0.01 * 10_000_000 * 0.99


def test_reproducible_and_windows() -> None:
    a = run_backtest(prices(), cfg(window_type=WindowType.EXPANDING))
    b = run_backtest(prices(), cfg(window_type=WindowType.EXPANDING))
    for x, y in zip(a.results, b.results, strict=True):
        pd.testing.assert_series_equal(x.equity, y.equity)
    c = run_backtest(prices(), cfg())
    assert not a.results[2].weights.equals(c.results[2].weights)


def test_exclusions_and_errors() -> None:
    res = run_backtest(prices(), cfg(strategies=[Strategy.MAX_SHARPE, Strategy.TARGET_RETURN,
                                                 Strategy.EQUAL_WEIGHT]))
    assert set(res.excluded) == {Strategy.MAX_SHARPE, Strategy.TARGET_RETURN}
    assert len(res.results) == 1
    with pytest.raises(ACPOError, match="trop court"):
        run_backtest(prices().iloc[:40], cfg())
    imp = run_backtest(prices(), cfg(strategies=[Strategy.TARGET_RETURN], target_return=5.0))
    r = imp.results[0]
    assert r.rebalances == 0 and r.skipped > 0
    assert (r.equity == 10_000_000).all()                    # jamais investi : trésorerie
    assert any("non effectué" in e.message for e in imp.events)


def test_performance_metrics() -> None:
    v = pd.Series([100.0, 110.0, 99.0, 120.0], index=DATES[:4])
    m = performance(v, 52, rf=0.0, benchmark=v * 2)
    assert m["rendement_total"] == pytest.approx(0.2)
    assert m["perte_max"] == pytest.approx(-0.1)
    assert m["beta"] == pytest.approx(1.0) and m["tracking_error"] == pytest.approx(0.0)
    assert m["rendement_annuel"] == pytest.approx(1.2 ** (52 / 3) - 1)
