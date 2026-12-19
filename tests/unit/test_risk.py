"""Phase 6 — mesures de risque, Monte Carlo et stress tests, vérifiés sur des valeurs connues."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from acpo.quant import descriptive as ds
from acpo.risk import measures as rm
from acpo.risk import stress as st
from acpo.risk.montecarlo import MCConfig, MCModel, estimate_dof, simulate

SYMS = ["A", "B", "C"]
W = pd.Series([0.5, 0.3, 0.2], index=SYMS)


def _returns(t: int = 520, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    cov = np.array([[4, 1, 0.5], [1, 9, 2], [0.5, 2, 16]]) * 1e-4
    x = rng.multivariate_normal([0.002, 0.003, 0.004], cov, size=t)
    return pd.DataFrame(x, columns=SYMS, index=pd.date_range("2015-01-02", periods=t,
                                                               freq="W-FRI"))


def test_normal_var_cvar_reference_values() -> None:
    assert rm.normal_var(0.0, 1.0, 0.95) == pytest.approx(1.644854, abs=1e-6)
    assert rm.normal_cvar(0.0, 1.0, 0.95) == pytest.approx(2.062713, abs=1e-6)
    assert rm.normal_var(0.0, 1.0, 0.99) == pytest.approx(2.326348, abs=1e-6)
    assert rm.normal_var(0.01, 0.02, 0.95) == pytest.approx(-0.01 + 0.02 * 1.644854, abs=1e-8)
    assert rm.cornish_fisher_var(0.0, 1.0, 0.0, 0.0, 0.95) == pytest.approx(1.644854, abs=1e-6)
    # Asymétrie négative et queues épaisses : VaR modifiée plus élevée.
    assert rm.cornish_fisher_var(0.0, 1.0, -1.0, 3.0, 0.99) > rm.normal_var(0.0, 1.0, 0.99)


def test_euler_contributions_sum_to_volatility() -> None:
    cov = pd.DataFrame(np.array([[0.04, 0.01, 0.0], [0.01, 0.09, 0.02], [0.0, 0.02, 0.16]]),
                       index=SYMS, columns=SYMS)
    c = rm.risk_contributions(W, cov)
    sigma = float(np.sqrt(W @ cov @ W))
    assert c["contribution"].sum() == pytest.approx(sigma)
    assert c["part_risque"].sum() == pytest.approx(1.0)
    diag = pd.DataFrame(np.diag([0.04, 0.09, 0.16]), index=SYMS, columns=SYMS)
    d = rm.risk_contributions(W, diag)
    expected = W ** 2 * np.diag(diag) / float(W ** 2 @ np.diag(diag))
    assert np.allclose(d["part_risque"], expected)


def test_cvar_contributions_sum_to_cvar() -> None:
    r = _returns(t=200)
    contrib = rm.cvar_contributions(W, r, 0.95)          # k = 10 exactement
    port = rm.portfolio_returns(W, r)
    assert contrib.sum() == pytest.approx(ds.historical_cvar(port, 0.95))


def test_concentration() -> None:
    hhi, eff, sec, sec_hhi = rm.concentration(pd.Series(0.25, index=list("ABCD")),
                                              {"A": "X", "B": "X", "C": "Y", "D": "Y"})
    assert hhi == pytest.approx(0.25) and eff == pytest.approx(4)
    assert sec["X"] == pytest.approx(0.5) and sec_hhi == pytest.approx(0.5)


def test_risk_report_consistency() -> None:
    r = _returns(t=5000)
    cov = r.cov() * 52
    rep = rm.risk_report(W, r, cov, 52, {"A": "S1", "B": "S1", "C": "S2"}, horizon=4)
    port = rm.portfolio_returns(W, r)
    assert rep.vol_annual == pytest.approx(float(np.sqrt(W @ cov @ W)))
    lvl = rep.levels[0]
    assert lvl.var_hist == pytest.approx(lvl.var_normal, rel=0.06)   # données gaussiennes
    assert lvl.cvar_hist >= lvl.var_hist and lvl.cvar_normal >= lvl.var_normal
    h = rep.horizon_levels[0]
    mu, sig = float(port.mean()), float(port.std(ddof=1))
    assert h.var_normal == pytest.approx(-(4 * mu - 2 * sig * 1.6448536), rel=1e-6)
    assert rep.sector_weights["S1"] == pytest.approx(0.8)
    with pytest.raises(ValueError):
        rm.risk_report(W * 2, r, cov, 52, {})
    with pytest.raises(ValueError):
        rm.risk_report(W, r.iloc[:10], cov, 52, {})


def test_liquidity_exposure_days() -> None:
    df = rm.liquidity_exposure(W, 100_000_000, {"A": 10_000_000, "B": 1_000_000},
                               {"A": 0.95, "B": 0.4}, participation=0.1, max_days=20,
                               min_trading_ratio=0.5)
    assert df.loc["A", "jours_liquidation"] == pytest.approx(50.0)   # 50 M / (10 % × 10 M)
    assert df.loc["A", "peu_liquide"]
    assert np.isinf(df.loc["C", "jours_liquidation"]) and df.loc["C", "peu_liquide"]
    small = rm.liquidity_exposure(pd.Series({"A": 1.0}), 1_000_000, {"A": 10_000_000},
                                  {"A": 0.95}, participation=0.1, max_days=20)
    assert not small.loc["A", "peu_liquide"]


# --- Monte Carlo ----------------------------------------------------------

def test_monte_carlo_reproducible_and_normal_matches_theory() -> None:
    r = _returns(t=1000)
    cfg = MCConfig(MCModel.NORMAL, horizon=1, n_paths=200_000, seed=7)
    a, b = simulate(W, r, cfg), simulate(W, r, cfg)
    assert np.array_equal(a.terminal, b.terminal)
    port = rm.portfolio_returns(W, r)
    ref = rm.normal_var(float(port.mean()), float(port.std(ddof=1)), 0.95)
    assert a.var95 == pytest.approx(ref, rel=0.02)
    assert 0 <= a.prob_loss <= 1 and a.cvar99 >= a.var99 >= a.var95
    assert (a.fan["p5"] <= a.fan["p50"]).all() and (a.fan["p50"] <= a.fan["p95"]).all()


def test_bootstrap_draws_only_observed_returns() -> None:
    r = _returns(t=100)
    res = simulate(W, r, MCConfig(MCModel.BOOTSTRAP, horizon=1, n_paths=2000, seed=3))
    observed = set(np.round(rm.portfolio_returns(W, r).to_numpy(), 12))
    assert set(np.round(res.terminal, 12)) <= observed
    blk = simulate(W, r, MCConfig(MCModel.BLOCK, horizon=10, n_paths=500, seed=3,
                                  block_size=4))
    assert blk.fan.shape == (11, 5) and blk.fan.iloc[0].eq(1.0).all()


def test_student_model_and_dof() -> None:
    rng = np.random.default_rng(2)
    heavy = rng.standard_t(5, size=200_000)
    assert 4.5 < estimate_dof(heavy) < 7.5   # vrai ν = 5
    assert estimate_dof(rng.standard_normal(10_000)) >= 50
    r = _returns(t=300)
    res = simulate(W, r, MCConfig(MCModel.STUDENT, horizon=4, n_paths=5000, seed=1))
    assert res.dof is not None and res.assumptions and res.limits
    with pytest.raises(ValueError):
        simulate(W, r, MCConfig(n_paths=10))


# --- Stress ---------------------------------------------------------------

def test_hypothetical_shocks() -> None:
    assert st.uniform_shock(W, -0.2).portfolio_return == pytest.approx(-0.2)
    s = st.sector_shock(W, {"A": "Banques", "B": "Télécoms", "C": "Banques"}, "Banques", -0.3)
    assert s.portfolio_return == pytest.approx(-0.3 * 0.7)
    assert s.loss(1_000_000) == pytest.approx(210_000)
    b = st.beta_shock(W, {"A": 1.2, "B": 0.5, "C": None}, -0.1, "BRVM-C")
    assert b.portfolio_return == pytest.approx(-0.1 * (0.5 * 1.2 + 0.3 * 0.5 + 0.2 * 1.0))
    assert any("supposé égal à 1" in a for a in b.assumptions)


def test_historical_worst_window_matches_brute_force() -> None:
    r = _returns(t=200)
    res = st.historical_worst(W, r, 4)
    assert res is not None
    port = rm.portfolio_returns(W, r).to_numpy()
    brute = min(np.prod(1 + port[i:i + 4]) - 1 for i in range(len(port) - 3))
    assert res.portfolio_return == pytest.approx(brute)
    assert st.historical_worst(W, r.iloc[:3], 4) is None


def test_correlation_sensitivity() -> None:
    cov = pd.DataFrame(np.array([[0.04, 0.0, 0.0], [0.0, 0.09, 0.0], [0.0, 0.0, 0.16]]),
                       index=SYMS, columns=SYMS)
    df = st.correlation_sensitivity(W, cov, 52, 0.0)
    assert df.loc[1.0, "volatilite"] == pytest.approx(0.5 * 0.2 + 0.3 * 0.3 + 0.2 * 0.4)
    assert df.loc[0.0, "volatilite"] == pytest.approx(float(np.sqrt(W ** 2 @ np.diag(cov))))
    assert df["volatilite"].is_monotonic_increasing and df["var95"].is_monotonic_increasing
