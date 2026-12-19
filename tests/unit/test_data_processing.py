from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from acpo.core.enums import CorporateActionType, Frequency
from acpo.core.errors import InsufficientDataError
from acpo.core.models import CorporateAction, Dividend
from acpo.data.calendar import market_calendar, sessions_per_year
from acpo.data.cleaning import detect_outliers, fill_missing, missing_report, robust_zscores
from acpo.data.corporate_actions import (
    adjust_prices,
    check_unadjusted_splits,
    simple_from_index,
    total_return_index,
)
from acpo.data.frequency import resample_prices, staleness_days
from acpo.data.liquidity import illiquid_symbols, liquidity_metrics


def bdays(start: str, n: int) -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n, name="date")


def test_outliers_detects_reversal_spike() -> None:
    rng = np.random.default_rng(0)
    idx = bdays("2024-01-01", 120)
    p = pd.Series(1000 * np.exp(np.cumsum(rng.normal(0, 0.01, 120))), index=idx)
    p.iloc[60] *= 10          # erreur de saisie (zéro en trop)
    out = detect_outliers(pd.DataFrame({"TSTA": p}))
    assert len(out) >= 1
    assert out[0].date == idx[60] and "aller-retour" in out[0].reason


def test_robust_z_ignores_zero_returns() -> None:
    r = pd.Series([0.0] * 50 + [0.01, -0.01] * 10)
    z = robust_zscores(r)
    assert np.isfinite(z.iloc[-1])
    assert robust_zscores(pd.Series([0.0] * 30)).isna().all()


def test_missing_report_and_fill() -> None:
    idx = bdays("2024-01-01", 10)
    prices = pd.DataFrame({"A": [1, 2, np.nan, np.nan, np.nan, 3, 4, 5, 6, 7.0],
                           "B": [np.nan, np.nan, 10, 10, 11, 12, np.nan, 13, 13, 14.0]},
                          index=idx)
    cal = market_calendar(prices)
    rep = missing_report(prices, cal)
    assert rep.loc["A", "manquantes"] == 3 and rep.loc["A", "plus_long_trou"] == 3
    assert rep.loc["B", "seances_attendues"] == 8       # depuis la 1re cotation
    filled, mask = fill_missing(prices, cal, method="ffill", limit=2)
    assert filled["A"].iloc[2:4].tolist() == [2, 2] and np.isnan(filled["A"].iloc[4])
    assert mask["A"].sum() == 2 and not mask["B"].iloc[0]   # jamais avant la 1re cotation
    same, m0 = fill_missing(prices, cal)
    assert same.isna().sum().sum() == prices.isna().sum().sum() and not m0.any().any()
    with pytest.raises(ValueError):
        fill_missing(prices, cal, method="interpolation")


def test_split_adjustment_and_total_return() -> None:
    idx = pd.DatetimeIndex(pd.to_datetime(["2024-01-02", "2024-01-03", "2024-01-04",
                                           "2024-01-05"]))
    raw = pd.Series([1000.0, 1010.0, 101.0, 102.0], index=idx)       # split 1:10 le 04/01
    split = CorporateAction("T", date(2024, 1, 4), CorporateActionType.SPLIT, "s", ratio=10)
    adj = adjust_prices(raw, [split])
    assert adj.prices.tolist() == pytest.approx([100.0, 101.0, 101.0, 102.0])
    assert check_unadjusted_splits(raw) == [(idx[2], 0.1)]
    div = Dividend("T", date(2024, 1, 5), 5.0, "s")                  # 5 FCFA par action
    tri, warns = total_return_index(raw, [div], [split])
    r = simple_from_index(tri)
    assert r.iloc[2] == pytest.approx(0.0)
    assert r.iloc[3] == pytest.approx((102 + 5) / 101 - 1)
    assert tri.iloc[0] == 100.0 and warns == []
    rights = CorporateAction("T", date(2024, 1, 3), CorporateActionType.RIGHTS_ISSUE, "s")
    assert "non ajustée" in adjust_prices(raw, [rights]).warnings[0]


def test_dividend_on_non_trading_day_is_shifted() -> None:
    idx = pd.DatetimeIndex(pd.to_datetime(["2024-01-02", "2024-01-04"]))
    tri, warns = total_return_index(pd.Series([100.0, 100.0], index=idx),
                                    [Dividend("T", date(2024, 1, 3), 2.0, "s")])
    assert tri.iloc[1] == pytest.approx(102.0) and "rattaché" in warns[0]


def test_sessions_per_year() -> None:
    cal = pd.bdate_range("2022-01-03", "2023-12-29")
    spy = sessions_per_year(cal)
    assert spy.method == "médiane des années complètes" and spy.years_used == (2022, 2023)
    assert spy.value == pytest.approx(260)
    part = sessions_per_year(pd.bdate_range("2024-03-01", periods=60))
    assert part.method == "extrapolation" and 240 < part.value < 270
    with pytest.raises(InsufficientDataError):
        sessions_per_year(pd.bdate_range("2024-01-01", periods=5))


def test_resample_weekly_last_obs_and_staleness() -> None:
    idx = bdays("2024-01-01", 10)                 # lun 01/01 → ven 12/01
    prices = pd.DataFrame({"A": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10.0],
                           "B": [5, np.nan, np.nan, np.nan, np.nan] + [np.nan] * 5}, index=idx)
    res = resample_prices(prices, Frequency.WEEKLY)
    assert res.prices["A"].tolist() == [5, 10]
    assert res.prices["B"].iloc[0] == 5 and np.isnan(res.prices["B"].iloc[1])   # pas de report
    st = staleness_days(res)
    assert st["A"].tolist() == [0, 0] and st["B"].iloc[0] == 4
    assert res.n_obs["B"].tolist() == [1, 0]
    monthly = resample_prices(prices, Frequency.MONTHLY)
    assert monthly.prices["A"].iloc[-1] == 10
    assert resample_prices(prices, Frequency.DAILY).prices is prices


def test_liquidity_metrics() -> None:
    idx = bdays("2024-01-01", 10)
    close = pd.DataFrame({"LIQ": np.linspace(100, 110, 10),
                          "ILQ": [50, 50, 50, 51, 51, 51, 51, 52, 52, 52.0]}, index=idx)
    vol = pd.DataFrame({"LIQ": [100.0] * 10, "ILQ": [0, 0, 0, 10, 0, 0, 0, 5, 0, 0.0]}, index=idx)
    val = close * vol
    m = liquidity_metrics(close, vol, val, idx)
    assert m.loc["LIQ", "taux_echange"] == 1.0 and m.loc["ILQ", "taux_echange"] == 0.2
    assert m.loc["ILQ", "ratio_rendements_nuls"] == pytest.approx(7 / 9)
    assert m.loc["ILQ", "volume_moyen"] == pytest.approx(1.5)
    assert m.loc["ILQ", "derniere_seance_echange"] == idx[7]
    assert m.loc["ILQ", "amihud"] > m.loc["LIQ", "amihud"]
    assert illiquid_symbols(m, 0.5) == ["ILQ"]
    m2 = liquidity_metrics(close, None, None, idx)
    assert np.isnan(m2.loc["LIQ", "taux_echange"]) and illiquid_symbols(m2, 0.5) == []
