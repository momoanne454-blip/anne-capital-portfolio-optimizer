"""Phase 4 — calculs statistiques et financiers, vérifiés sur des valeurs connues."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from acpo.core.enums import Frequency, ReturnType
from acpo.core.errors import IllConditionedMatrixError, InsufficientDataError
from acpo.quant import descriptive as ds
from acpo.quant.analysis import analyze_assets
from acpo.quant.covariance import (
    CovarianceMethod,
    cov_to_corr,
    estimate_covariance,
    pairwise_correlation,
)
from acpo.quant.interpretation import interpret
from acpo.quant.performance import (
    downside_deviation,
    market_model,
    sharpe_ratio,
    sortino_ratio,
)
from acpo.quant.returns import GapPolicy, annualization_for, compute_returns


def _idx(n: int, freq: str = "W-FRI") -> pd.DatetimeIndex:
    return pd.date_range("2020-01-03", periods=n, freq=freq)


# --- Rendements -----------------------------------------------------------

def test_simple_and_log_returns_exact():
    px = pd.DataFrame({"A": [100.0, 110.0, 99.0]}, index=_idx(3))
    simple = compute_returns(px, ReturnType.SIMPLE).data["A"].to_numpy()
    log = compute_returns(px, ReturnType.LOG).data["A"].to_numpy()
    assert simple == pytest.approx([0.10, -0.10])
    assert log == pytest.approx([math.log(1.1), math.log(0.9)])


def test_gap_policies():
    px = pd.DataFrame({"A": [100.0, np.nan, 121.0, 133.1]}, index=_idx(4))
    drop = compute_returns(px, gap_policy=GapPolicy.DROP)
    assert drop.data["A"].isna().tolist() == [True, True, False]
    span = compute_returns(px, gap_policy=GapPolicy.SPAN)
    assert span.data["A"].iloc[1] == pytest.approx(0.21)
    assert span.periods_spanned["A"].tolist() == [0, 2, 1]


def test_non_positive_price_rejected():
    px = pd.DataFrame({"A": [100.0, 0.0]}, index=_idx(2))
    with pytest.raises(ValueError):
        compute_returns(px)


def test_annualization_factors():
    assert annualization_for(Frequency.WEEKLY).periods_per_year == 52
    assert annualization_for(Frequency.MONTHLY).periods_per_year == 12
    # Calendrier journalier observé : exactement 240 séances par année complète.
    dates = []
    for y in (2021, 2022):
        bd = pd.bdate_range(f"{y}-01-04", f"{y}-12-31")
        dates.extend(bd[np.linspace(0, len(bd) - 1, 240).astype(int)])
    px = pd.DataFrame({"A": 100.0}, index=pd.DatetimeIndex(dates))
    assert annualization_for(Frequency.DAILY, px).periods_per_year == 240
    with pytest.raises(InsufficientDataError):
        annualization_for(Frequency.DAILY, None)


# --- Statistiques descriptives --------------------------------------------

def test_drawdown_known_path():
    r = pd.Series([0.1, -0.5, 0.2, 1.0], index=_idx(4))
    dd = ds.drawdown(r)
    assert dd.max_drawdown == pytest.approx(-0.5)
    assert dd.peak == r.index[0] and dd.trough == r.index[1] and dd.recovery == r.index[3]
    immediate = ds.drawdown(pd.Series([-0.2, 0.1], index=_idx(2)))
    assert immediate.max_drawdown == pytest.approx(-0.2)
    assert immediate.recovery is None
    assert ds.drawdown(pd.Series([0.01, 0.02], index=_idx(2))).max_drawdown == 0.0


def test_cumulative_return():
    assert ds.cumulative_return(pd.Series([0.1, -0.1])) == pytest.approx(1.1 * 0.9 - 1)


def test_historical_var_cvar_reference():
    r = pd.Series(np.arange(-50, 50) / 100.0)
    # Quantile empirique 5 % (interpolation linéaire) : -0,46 + 0,95 × 0,01.
    assert ds.historical_var(r, 0.95) == pytest.approx(0.4505)
    assert ds.historical_cvar(r, 0.95) == pytest.approx(0.48)
    assert ds.historical_cvar(r, 0.99) >= ds.historical_var(r, 0.99)
    # k = 2,5 pertes : (0,50 + 0,49 + 0,5 × 0,48) / 2,5
    assert ds.historical_cvar(r, 0.975) == pytest.approx((0.50 + 0.49 + 0.24) / 2.5)
    # Égalités : la valeur ne dépend pas du nombre de scénarios ex aequo au quantile.
    ties = pd.Series([-0.1] * 3 + [0.0] * 57)
    assert ds.historical_cvar(ties, 0.95) == pytest.approx(0.1)
    with pytest.raises(ValueError):
        ds.historical_var(r, 1.2)


def test_skewness_kurtosis_match_adjusted_estimators():
    x = pd.Series([1.0, 2.0, 3.0, 4.0, 10.0])
    n = len(x)
    m = x.mean()
    m2, m3, m4 = ((x - m) ** 2).mean(), ((x - m) ** 3).mean(), ((x - m) ** 4).mean()
    g1 = m3 / m2 ** 1.5
    big_g1 = g1 * math.sqrt(n * (n - 1)) / (n - 2)
    g2 = m4 / m2 ** 2 - 3
    big_g2 = ((n + 1) * g2 + 6) * (n - 1) / ((n - 2) * (n - 3))
    assert ds.sample_skewness(x) == pytest.approx(big_g1)
    assert ds.sample_excess_kurtosis(x) == pytest.approx(big_g2)
    normal = pd.Series(np.random.default_rng(1).normal(size=200_000))
    assert abs(ds.sample_excess_kurtosis(normal)) < 0.05


# --- Ratios ---------------------------------------------------------------

def test_sharpe_formula():
    # (0,004 × 52 − 0,06) / (0,03 × √52)
    assert sharpe_ratio(0.004, 0.03, 52, 0.06) == pytest.approx(
        (0.208 - 0.06) / (0.03 * math.sqrt(52)))
    assert math.isnan(sharpe_ratio(0.01, 0.0, 52, 0.0))


def test_sortino_hand_computed():
    r = pd.Series([0.02, -0.01, 0.03, -0.02])
    mar = 0.052 / 52  # 0,001
    dd = math.sqrt(((-0.011) ** 2 + (-0.021) ** 2) / 4) * math.sqrt(52)
    assert downside_deviation(r, mar, 52) == pytest.approx(dd)
    assert sortino_ratio(r, 52, 0.052) == pytest.approx((0.005 * 52 - 0.052) / dd)


def test_market_model_exact_beta_and_alpha():
    rng = np.random.default_rng(7)
    m = pd.Series(rng.normal(0.002, 0.02, 120), index=_idx(120))
    rf = 0.052
    rf_p = rf / 52
    a = rf_p + 0.001 + 1.5 * (m - rf_p)
    mm = market_model(a, m, 52, rf)
    assert mm is not None
    assert mm.beta == pytest.approx(1.5)
    assert mm.alpha_annual == pytest.approx(0.052)
    assert mm.r_squared == pytest.approx(1.0)
    no_rf = market_model(a, m, 52, None)
    assert no_rf is not None and no_rf.alpha_annual is None
    assert no_rf.beta == pytest.approx(1.5)
    # Bêta = Cov / Var, quelle que soit la méthode.
    noisy = a + rng.normal(0, 0.01, 120)
    mm2 = market_model(noisy, m, 52, None)
    assert mm2 is not None
    assert mm2.beta == pytest.approx(np.cov(noisy, m)[0, 1] / m.var(ddof=1))
    assert market_model(a.iloc[:5], m.iloc[:5], 52, rf) is None


# --- Covariance -----------------------------------------------------------

def _random_returns(n: int = 200, k: int = 4, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    a = rng.normal(size=(k, k))
    x = rng.normal(size=(n, k)) @ a * 0.01
    return pd.DataFrame(x, index=_idx(n), columns=[f"T{i}" for i in range(k)])


def test_sample_covariance_matches_numpy():
    r = _random_returns()
    est = estimate_covariance(r, 52, CovarianceMethod.SAMPLE)
    assert np.allclose(est.periodic.to_numpy(), np.cov(r.to_numpy(), rowvar=False, ddof=1))
    assert np.allclose(est.annual, est.periodic * 52)
    assert np.allclose(est.volatilities, r.std(ddof=1) * math.sqrt(52))
    assert np.allclose(np.diag(est.correlation), 1.0)
    assert est.well_conditioned and est.shrinkage is None


def test_ledoit_wolf_matches_sklearn_and_shrinks():
    from sklearn.covariance import ledoit_wolf

    r = _random_returns(n=60, k=10)
    est = estimate_covariance(r, 52, CovarianceMethod.LEDOIT_WOLF)
    ref, shrink = ledoit_wolf(r.to_numpy())
    n = len(r)
    assert np.allclose(est.periodic.to_numpy(), ref * n / (n - 1))
    assert est.shrinkage == pytest.approx(shrink)
    assert 0.0 <= est.shrinkage <= 1.0
    sample = estimate_covariance(r, 52, CovarianceMethod.SAMPLE)
    assert est.condition_number < sample.condition_number
    oas = estimate_covariance(r, 52, CovarianceMethod.OAS)
    assert oas.shrinkage is not None and 0.0 <= oas.shrinkage <= 1.0


def test_singular_matrix_detected():
    r = _random_returns()
    r["DUP"] = r["T0"]
    est = estimate_covariance(r, 52, CovarianceMethod.SAMPLE)
    assert not est.well_conditioned
    assert any("singulière" in w for w in est.warnings)
    with pytest.raises(IllConditionedMatrixError):
        est.require_well_conditioned()


def test_covariance_needs_common_dates():
    r = _random_returns(n=100)
    r.iloc[:60, 0] = np.nan
    with pytest.raises(InsufficientDataError):
        estimate_covariance(r, 52, min_obs=52)
    corr, common = pairwise_correlation(r, min_obs=30)
    assert common.loc["T0", "T1"] == 40
    assert corr.loc["T0", "T1"] == pytest.approx(r["T0"].corr(r["T1"]))


def test_cov_to_corr():
    cov = pd.DataFrame([[4.0, 2.0], [2.0, 9.0]], index=["a", "b"], columns=["a", "b"])
    assert cov_to_corr(cov).loc["a", "b"] == pytest.approx(2.0 / 6.0)


# --- Analyse complète -----------------------------------------------------

def _daily_prices(n_weeks: int = 120, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2022-01-03", periods=n_weeks * 5)
    data = {s: 1000 * np.exp(np.cumsum(rng.normal(0.0004, 0.012, len(idx))))
            for s in ("AAA", "BBB")}
    df = pd.DataFrame(data, index=idx)
    df["NEW"] = np.nan
    df.iloc[-60:, 2] = 5000.0 * np.exp(np.cumsum(rng.normal(0, 0.01, 60)))
    return df


def test_analyze_assets_consistency():
    px = _daily_prices()
    bench = px[["AAA", "BBB"]].mean(axis=1)
    res = analyze_assets(px, Frequency.WEEKLY, rf_annual=0.03, benchmark=bench,
                         benchmark_name="TEST", min_obs=52)
    assert set(res.metrics) == {"AAA", "BBB"}
    assert "NEW" in res.excluded and "minimum 52" in res.excluded["NEW"]
    m = res.metrics["AAA"]
    weekly = px["AAA"].resample("W-FRI").last().pct_change().dropna()
    assert m.n_obs == len(weekly)
    assert m.mean == pytest.approx(weekly.mean())
    assert m.mean_annual == pytest.approx(weekly.mean() * 52)
    assert m.vol_annual == pytest.approx(weekly.std(ddof=1) * math.sqrt(52))
    assert m.variance == pytest.approx(m.std ** 2)
    assert m.sharpe == pytest.approx((m.mean_annual - 0.03) / m.vol_annual)
    assert m.cvar95 >= m.var95 and m.cvar99 >= m.var99
    assert m.beta is not None and m.alpha_annual is not None
    assert m.cumulative == pytest.approx(
        px["AAA"].resample("W-FRI").last().iloc[-1] / px["AAA"].iloc[4] - 1, rel=1e-9)
    assert not res.table().empty


def test_analyze_without_rf_or_benchmark():
    res = analyze_assets(_daily_prices(), Frequency.WEEKLY, min_obs=52)
    m = res.metrics["AAA"]
    assert m.sharpe is None and m.sortino is None and m.alpha_annual is None and m.beta is None
    assert any("Taux sans risque non renseigné" in n for n in res.notes)
    lines = dict(interpret(m, res))
    assert "Non calculés" in lines["Sharpe / Sortino"]
    assert "VaR historique" in lines


def test_analyze_excludes_gappy_series():
    px = _daily_prices()
    px.loc[px.index[::4], "BBB"] = np.nan  # ~50 % des rendements perdus
    res = analyze_assets(px, Frequency.DAILY, min_obs=52)
    assert "BBB" in res.excluded and "sans rendement" in res.excluded["BBB"]


def test_interpretation_with_rf():
    px = _daily_prices()
    res = analyze_assets(px, Frequency.WEEKLY, rf_annual=0.03,
                         benchmark=px[["AAA", "BBB"]].mean(axis=1), benchmark_name="TEST")
    lines = dict(interpret(res.metrics["AAA"], res))
    assert "Ratio de Sharpe" in lines and "Bêta" in lines and "Alpha de Jensen" in lines
