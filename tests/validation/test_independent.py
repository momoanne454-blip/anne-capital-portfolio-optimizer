"""Phase 11 — validation croisée : chaque calcul d'ACPO est comparé à une implémentation
indépendante (SciPy, scikit-learn, formules écrites à la main) sur des jeux synthétiques
contrôlés et tirés aléatoirement (graines fixes : résultats reproductibles)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from scipy.optimize import linprog, minimize
from scipy.stats import norm
from sklearn.covariance import LedoitWolf

from acpo.core.enums import ReturnType
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method, OptimizationInput, optimize
from acpo.quant.covariance import CovarianceMethod, estimate_covariance
from acpo.quant.descriptive import drawdown, historical_cvar, historical_var
from acpo.quant.returns import compute_returns
from acpo.risk.measures import normal_cvar, normal_var, risk_contributions

SEEDS = range(8)
TOL_W = 1e-6


def problem(seed: int, n: int = 6, t: int = 260) -> tuple[OptimizationInput, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    syms = [f"T{i}" for i in range(n)]
    a = rng.normal(size=(n, n))
    corr = a @ a.T
    d = np.sqrt(np.diag(corr))
    corr = corr / np.outer(d, d) * 0.6 + np.eye(n) * 0.4
    vol = rng.uniform(0.12, 0.40, n)
    cov = np.outer(vol, vol) * corr
    mu = rng.uniform(0.02, 0.25, n)
    scen = pd.DataFrame(rng.multivariate_normal(mu / 52, cov / 52, size=t), columns=syms)
    return (OptimizationInput(pd.Series(mu, index=syms),
                              pd.DataFrame(cov, index=syms, columns=syms), 52, 0.03, scen),
            scen)


def slsqp(obj, n: int, bounds, cons=()):  # type: ignore[no-untyped-def]
    best = None
    rng = np.random.default_rng(0)
    for k in range(6):
        x0 = np.full(n, 1 / n) if k == 0 else rng.dirichlet(np.ones(n))
        r = minimize(obj, x0, method="SLSQP", bounds=bounds,
                     constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1}, *cons],
                     options={"ftol": 1e-12, "maxiter": 500})
        if r.success and (best is None or r.fun < best.fun):
            best = r
    assert best is not None
    return best


def check_feasible(w: np.ndarray, lo: float, hi: float) -> None:
    assert w.sum() == pytest.approx(1.0, abs=TOL_W)
    assert (w >= lo - TOL_W).all() and (w <= hi + TOL_W).all()


# ------------------------------------------------------------------- rendements et risque
def test_returns_match_manual_formulas() -> None:
    rng = np.random.default_rng(1)
    px = pd.DataFrame(np.exp(np.cumsum(rng.normal(0, 0.02, (50, 3)), axis=0)) * 1000,
                      index=pd.bdate_range("2024-01-01", periods=50), columns=list("ABC"))
    s = compute_returns(px, ReturnType.SIMPLE).data
    lg = compute_returns(px, ReturnType.LOG).data
    p = px.to_numpy()
    np.testing.assert_allclose(s.to_numpy(), p[1:] / p[:-1] - 1, rtol=1e-12)
    np.testing.assert_allclose(lg.to_numpy(), np.log(p[1:] / p[:-1]), rtol=1e-12)


@pytest.mark.parametrize("seed", SEEDS)
def test_ledoit_wolf_matches_sklearn(seed: int) -> None:
    _inp, scen = problem(seed)
    est = estimate_covariance(scen, 52, CovarianceMethod.LEDOIT_WOLF)
    n = len(scen)
    lw = LedoitWolf().fit(scen.to_numpy())
    ref = lw.covariance_ * n / (n - 1)   # ACPO ramène sklearn (÷ n) à l'échelle non biaisée
    assert est.shrinkage == pytest.approx(lw.shrinkage_)
    np.testing.assert_allclose(est.periodic.to_numpy(), ref, rtol=1e-8, atol=1e-12)
    sample = estimate_covariance(scen, 52, CovarianceMethod.SAMPLE)
    np.testing.assert_allclose(sample.periodic.to_numpy(), np.cov(scen.to_numpy().T, ddof=1),
                               rtol=1e-10)
    np.testing.assert_allclose(sample.volatilities.to_numpy(),
                               scen.std(ddof=1).to_numpy() * np.sqrt(52), rtol=1e-10)


@pytest.mark.parametrize("seed", SEEDS)
def test_var_cvar_definitions(seed: int) -> None:
    r = pd.Series(np.random.default_rng(seed).standard_t(4, 1000) * 0.02)
    assert historical_var(r, 0.95) == pytest.approx(-np.quantile(r, 0.05))
    losses = np.sort(-r.to_numpy())[::-1]
    assert historical_cvar(r, 0.95) == pytest.approx(losses[:50].mean())  # 5 % de 1000
    assert historical_cvar(r, 0.99) >= historical_var(r, 0.99)
    mu, sd = 0.001, 0.02
    assert normal_var(mu, sd, 0.99) == pytest.approx(-norm.ppf(0.01, mu, sd))
    z = np.random.default_rng(seed).normal(mu, sd, 2_000_000)
    tail = -z[z <= norm.ppf(0.05, mu, sd)]
    assert normal_cvar(mu, sd, 0.95) == pytest.approx(tail.mean(), rel=5e-3)


def test_max_drawdown_brute_force() -> None:
    r = pd.Series(np.random.default_rng(3).normal(0.0005, 0.02, 400))
    w = np.r_[1.0, np.cumprod(1 + r.to_numpy())]
    ref = min(w[j] / w[: j + 1].max() - 1 for j in range(len(w)))
    assert drawdown(r).max_drawdown == pytest.approx(min(ref, 0.0), abs=1e-12)


@pytest.mark.parametrize("seed", SEEDS)
def test_risk_contributions_sum_to_volatility(seed: int) -> None:
    inp, _ = problem(seed)
    w = pd.Series(np.random.default_rng(seed).dirichlet(np.ones(6)), index=inp.symbols)
    c = risk_contributions(w, inp.cov)
    vol = float(np.sqrt(w @ inp.cov @ w))
    assert c["contribution"].sum() == pytest.approx(vol)
    assert c["part_risque"].sum() == pytest.approx(1.0)
    eps = 1e-6
    for s in inp.symbols[:2]:   # contribution marginale = dérivée numérique de σ
        w2 = w.copy()
        w2[s] += eps
        num = (np.sqrt(w2 @ inp.cov @ w2) - vol) / eps
        assert c.loc[s, "contribution_marginale"] == pytest.approx(num, rel=1e-4)


# ------------------------------------------------------------------------- optimisation
@pytest.mark.parametrize("seed", SEEDS)
def test_min_variance_long_only_capped_vs_scipy(seed: int) -> None:
    inp, _ = problem(seed)
    cap = 0.35
    res = optimize(inp, Method.MIN_VARIANCE, PortfolioConstraints(max_weight=cap))
    assert res.is_optimal
    w = res.weights.to_numpy()  # type: ignore[union-attr]
    check_feasible(w, 0.0, cap)
    s = inp.cov.to_numpy()
    ref = slsqp(lambda x: x @ s @ x, 6, [(0, cap)] * 6)
    assert w @ s @ w <= ref.fun * (1 + 1e-6) + 1e-12


@pytest.mark.parametrize("seed", SEEDS)
def test_max_sharpe_long_only_vs_scipy(seed: int) -> None:
    inp, _ = problem(seed)
    res = optimize(inp, Method.MAX_SHARPE, PortfolioConstraints())
    assert res.is_optimal
    s, m = inp.cov.to_numpy(), inp.mu.to_numpy()
    ref = slsqp(lambda x: -(x @ m - 0.03) / np.sqrt(x @ s @ x), 6, [(0, 1)] * 6)
    assert res.sharpe is not None and res.sharpe >= -ref.fun - 1e-6


@pytest.mark.parametrize("seed", SEEDS)
def test_target_return_and_max_vol_vs_scipy(seed: int) -> None:
    inp, _ = problem(seed)
    s, m = inp.cov.to_numpy(), inp.mu.to_numpy()
    target = float(np.quantile(m, 0.6))
    res = optimize(inp, Method.TARGET_RETURN, PortfolioConstraints(target_return=target))
    assert res.is_optimal
    w = res.weights.to_numpy()  # type: ignore[union-attr]
    assert w @ m >= target - 1e-6
    ref = slsqp(lambda x: x @ s @ x, 6, [(0, 1)] * 6,
                [{"type": "ineq", "fun": lambda x: x @ m - target}])
    assert w @ s @ w <= ref.fun * (1 + 1e-5) + 1e-12
    vmax = float(np.sqrt(ref.fun)) * 1.2
    r2 = optimize(inp, Method.MAX_RETURN, PortfolioConstraints(max_volatility=vmax))
    assert r2.is_optimal
    w2 = r2.weights.to_numpy()  # type: ignore[union-attr]
    assert np.sqrt(w2 @ s @ w2) <= vmax + 1e-6
    ref2 = slsqp(lambda x: -(x @ m), 6, [(0, 1)] * 6,
                 [{"type": "ineq", "fun": lambda x: vmax**2 - x @ s @ x}])
    assert w2 @ m >= -ref2.fun - 1e-5


@pytest.mark.parametrize("seed", SEEDS)
def test_min_cvar_vs_linprog(seed: int) -> None:
    inp, scen = problem(seed, t=200)
    beta = 0.95
    res = optimize(inp, Method.MIN_CVAR, PortfolioConstraints(), cvar_level=beta)
    assert res.is_optimal and res.cvar is not None
    r = scen.to_numpy()
    t, n = r.shape
    # Rockafellar–Uryasev : min α + 1/((1−β)T) Σ u_t ; u_t ≥ −r_t·w − α ; u ≥ 0.
    c = np.r_[np.zeros(n), 1.0, np.full(t, 1 / ((1 - beta) * t))]
    a_ub = np.hstack([-r, -np.ones((t, 1)), -np.eye(t)])
    a_eq = np.r_[np.ones(n), 0.0, np.zeros(t)][None, :]
    lp = linprog(c, A_ub=a_ub, b_ub=np.zeros(t), A_eq=a_eq, b_eq=[1.0],
                 bounds=[(0, 1)] * n + [(None, None)] + [(0, None)] * t, method="highs")
    assert lp.success
    w = res.weights.to_numpy()  # type: ignore[union-attr]
    assert historical_cvar(r @ w, beta) == pytest.approx(lp.fun, rel=1e-5, abs=1e-9)
    assert res.cvar == pytest.approx(lp.fun, rel=1e-5, abs=1e-9)


@pytest.mark.parametrize("seed", SEEDS[:4])
def test_mip_sector_and_cardinality_vs_enumeration(seed: int) -> None:
    """Variance minimale avec plafond sectoriel et au plus 3 titres : la solution SCIP est
    comparée à l'énumération exhaustive des sous-ensembles (SLSQP sur chacun)."""
    import itertools

    inp, _ = problem(seed)
    syms = inp.symbols
    sectors = {s: ("X" if i < 3 else "Y") for i, s in enumerate(syms)}
    cons = PortfolioConstraints(sector_max=0.6, sectors=sectors, max_assets=3)
    res = optimize(inp, Method.MIN_VARIANCE, cons)
    assert res.is_optimal, res.status.label
    w = res.weights  # type: ignore[union-attr]
    assert w is not None
    by = w.groupby(pd.Series(sectors)).sum()
    assert (by <= 0.6 + 1e-6).all() and (w.abs() > 1e-5).sum() <= 3
    s = inp.cov.to_numpy()
    best = np.inf
    for sub in itertools.combinations(range(6), 3):
        idx = list(sub)
        cs = s[np.ix_(idx, idx)]
        x_sec = [k for k, i in enumerate(idx) if i < 3]
        y_sec = [k for k, i in enumerate(idx) if i >= 3]
        if not x_sec or not y_sec:     # un seul secteur : plafond 60 % impossible
            continue
        r = slsqp(lambda x, cs=cs: x @ cs @ x, 3, [(0, 1)] * 3, [
            {"type": "ineq", "fun": lambda x, g=x_sec: 0.6 - x[g].sum()},
            {"type": "ineq", "fun": lambda x, g=y_sec: 0.6 - x[g].sum()}])
        best = min(best, r.fun)
    wv = w.to_numpy()
    assert wv @ s @ wv <= best * (1 + 1e-5) + 1e-12


def test_max_sharpe_with_cardinality_is_never_called_optimal() -> None:
    inp, _ = problem(0)
    res = optimize(inp, Method.MAX_SHARPE, PortfolioConstraints(max_assets=3))
    # Sharpe + cardinalité : recherche sur grille, optimalité non garantie → jamais « optimal ».
    assert not res.is_optimal
    assert "heuristique" in res.status.label.lower() or "garantie" in res.status.label.lower()


def test_incompatible_constraints_are_explained() -> None:
    inp, _ = problem(0)
    res = optimize(inp, Method.MIN_VARIANCE, PortfolioConstraints(max_weight=0.1))
    assert not res.is_optimal
    assert res.reasons and any("10" in r or "somme" in r.lower() for r in res.reasons)
