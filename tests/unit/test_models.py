from __future__ import annotations

from datetime import date

import pytest

from acpo.core.enums import CorporateActionType, Country, Sector, ValidationStatus
from acpo.core.errors import DataValidationError
from acpo.core.models import (
    CorporateAction,
    Dividend,
    PriceObservation,
    Security,
    isin_is_valid,
)


@pytest.mark.parametrize("isin", ["US0378331005", "FR0000120271", "GB0002634946"])
def test_isin_valid_known_codes(isin: str) -> None:
    assert isin_is_valid(isin)


@pytest.mark.parametrize("isin", ["US0378331006", "FR000012027", "us0378331005", "XX!!"])
def test_isin_invalid(isin: str) -> None:
    assert not isin_is_valid(isin)


def test_security_listing_window() -> None:
    s = Security("TEST", "Société Test", Country.CI, Sector.FINANCIALS,
                 listing_date=date(2010, 1, 4), delisting_date=date(2020, 6, 1))
    assert not s.is_listed_on(date(2009, 12, 31))
    assert s.is_listed_on(date(2015, 1, 1))
    assert not s.is_listed_on(date(2020, 6, 1))


@pytest.mark.parametrize("kwargs", [
    {"symbol": "bad sym", "name": "X", "country": Country.SN},
    {"symbol": "OK", "name": "  ", "country": Country.SN},
    {"symbol": "OK", "name": "X", "country": Country.SN, "isin": "US0378331006"},
    {"symbol": "OK", "name": "X", "country": Country.SN,
     "listing_date": date(2020, 1, 1), "delisting_date": date(2019, 1, 1)},
])
def test_security_rejects_invalid(kwargs: dict[str, object]) -> None:
    with pytest.raises(DataValidationError):
        Security(**kwargs)  # type: ignore[arg-type]


def test_price_observation_valid_and_traded() -> None:
    p = PriceObservation("TEST", date(2024, 1, 2), 1000.0, "src", open=990, high=1010,
                         low=985, volume=0, value_traded=0)
    assert p.traded is False
    assert p.status is ValidationStatus.RAW
    assert PriceObservation("TEST", date(2024, 1, 2), 1000.0, "src").traded is None


@pytest.mark.parametrize("kwargs", [
    {"close": 0.0},
    {"close": -5.0},
    {"close": float("nan")},
    {"close": 100.0, "high": 90.0, "low": 95.0},
    {"close": 120.0, "high": 110.0},
    {"close": 80.0, "low": 90.0},
    {"close": 100.0, "volume": -1},
    {"close": 100.0, "source_id": " "},
])
def test_price_observation_rejects(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {"symbol": "TEST", "obs_date": date(2024, 1, 2), "source_id": "src"}
    base.update(kwargs)
    with pytest.raises(DataValidationError):
        PriceObservation(**base)  # type: ignore[arg-type]


def test_dividend_rules() -> None:
    Dividend("TEST", date(2024, 6, 1), 500.0, "src", net_amount=450.0,
             payment_date=date(2024, 6, 15))
    with pytest.raises(DataValidationError):
        Dividend("TEST", date(2024, 6, 1), 500.0, "src", net_amount=600.0)
    with pytest.raises(DataValidationError):
        Dividend("TEST", date(2024, 6, 1), 500.0, "src", payment_date=date(2024, 5, 1))


def test_corporate_action_ratios() -> None:
    CorporateAction("TEST", date(2024, 1, 1), CorporateActionType.SPLIT, "src", ratio=10)
    CorporateAction("TEST", date(2024, 1, 1), CorporateActionType.SUSPENSION, "src")
    with pytest.raises(DataValidationError):
        CorporateAction("TEST", date(2024, 1, 1), CorporateActionType.SPLIT, "src", ratio=0.5)
    with pytest.raises(DataValidationError):
        CorporateAction("TEST", date(2024, 1, 1), CorporateActionType.REVERSE_SPLIT, "src",
                        ratio=10)
    with pytest.raises(DataValidationError):
        CorporateAction("TEST", date(2024, 1, 1), CorporateActionType.BONUS_ISSUE, "src")
