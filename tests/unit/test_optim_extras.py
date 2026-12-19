"""Phase 5 — Black-Litterman, allocation en actions, comparaison des méthodes."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from acpo.core.config import TransactionCosts
from acpo.optim.allocation import discrete_allocation
from acpo.optim.black_litterman import BLParameters, View, implied_risk_aversion, posterior
from acpo.optim.compare import metrics_table, weights_table
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method, OptimizationInput, optimize

SYMS = ["A", "B", "C"]
COV = pd.DataFrame(np.array([[0.04, 0.01, 0.0], [0.01, 0.09, 0.02], [0.0, 0.02, 0.16]]),
                   index=SYMS, columns=SYMS)
CAPS = {"A": 500.0, "B": 300.0, "C": 200.0}


def params(views: tuple[View, ...]) -> BLParameters:
    return BLParameters(0.05, "He & Litterman (1999)", 2.5, "Hypothèse de test", CAPS,
                        date(2026, 12, 18), "Test", views)


def test_bl_refuses_unjustified_parameters() -> None:
    reasons = BLParameters().validate(SYMS)
    assert any("τ" in r for r in reasons) and any("δ" in r for r in reasons)
    assert any("Capitalisations" in r for r in reasons) and any("vue" in r for r in reasons)
    assert BLParameters(0.05, "", 2.5, "x", CAPS, date(2026, 1, 1), "s",
                        (View({"A": 1}, 0.1),)).validate(SYMS) == [
        "Justifiez la valeur de τ (référence méthodologique)."]
    with pytest.raises(ValueError):
        posterior(COV, BLParameters(), 0.03)


def test_bl_equilibrium_and_consistent_view() -> None:
    rf = 0.03
    w = np.array([0.5, 0.3, 0.2])
    pi = 2.5 * COV.to_numpy() @ w
    # Vue égale au rendement d'équilibre : l'a posteriori reste l'équilibre.
    post = posterior(COV, params((View({"A": 1.0}, pi[0] + rf),)), rf)
    assert np.allclose(post.pi.to_numpy(), pi)
    assert np.allclose(post.mu.to_numpy(), pi + rf)
    assert np.allclose(post.market_weights.to_numpy(), w)


def test_bl_confident_view_dominates() -> None:
    rf = 0.03
    post = posterior(COV, params((View({"C": 1.0}, 0.25, confidence=0.9999),)), rf)
    assert post.mu["C"] == pytest.approx(0.25, abs=1e-3)
    low = posterior(COV, params((View({"C": 1.0}, 0.25, confidence=0.01),)), rf)
    assert abs(low.mu["C"] - (post.pi["C"] + rf)) < abs(post.mu["C"] - (post.pi["C"] + rf))
    assert (np.linalg.eigvalsh(post.cov.to_numpy()) > 0).all()


def test_implied_risk_aversion() -> None:
    r = pd.Series([0.01, -0.005, 0.02, 0.0, 0.004])
    expected = (r.mean() * 52 - 0.03) / (r.var(ddof=1) * 52)
    assert implied_risk_aversion(r, 52, 0.03) == pytest.approx(expected)


def test_discrete_allocation_budget_and_fees() -> None:
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    px = pd.Series({"A": 6500.0, "B": 18000.0, "C": 950.0})
    costs = TransactionCosts(brokerage_rate=0.006, exchange_fee_rate=0.001, tax_rate=0.18,
                             source="Barème de test")
    a = discrete_allocation(w, px, 1_000_000, costs)
    assert (a.lines["actions"] == a.lines["actions"].astype(int)).all()
    assert a.invested + (a.fees or 0) <= 1_000_000
    assert a.cash_left >= 0 and a.cash_left < 18000 * 1.01 + 1
    assert a.fees == pytest.approx(a.invested * 0.007 * 1.18)
    no_fee = discrete_allocation(w, px, 1_000_000)
    assert no_fee.fees is None and any("barème" in n for n in no_fee.notes)
    tiny = discrete_allocation(w, px, 10_000)
    assert any("insuffisant" in n for n in tiny.notes)
    with pytest.raises(ValueError):
        discrete_allocation(w, px.drop("C"), 1_000_000)


def test_compare_tables() -> None:
    mu = pd.Series([0.08, 0.12, 0.15], index=SYMS)
    inp = OptimizationInput(mu, COV, 52, 0.03)
    res = [optimize(inp, m, PortfolioConstraints()) for m in
           (Method.MIN_VARIANCE, Method.MAX_SHARPE)]
    wt = weights_table(res)
    assert list(wt.columns) == [Method.MIN_VARIANCE.value, Method.MAX_SHARPE.value]
    mt = metrics_table(res)
    assert mt.loc[Method.MAX_SHARPE.value, "Sharpe"] >= mt.loc[Method.MIN_VARIANCE.value,
                                                                "Sharpe"]
    assert mt.loc[Method.MIN_VARIANCE.value, "Volatilité"] <= mt.loc[Method.MAX_SHARPE.value,
                                                                    "Volatilité"]
