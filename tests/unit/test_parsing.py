from __future__ import annotations

from datetime import date, datetime

import pytest

from acpo.core.errors import DataValidationError
from acpo.data.parsing import parse_date_value, parse_french_long_date, parse_number


@pytest.mark.parametrize("raw,expected", [
    ("7 995", 7995.0), ("7\u00a0995", 7995.0), ("-0,06", -0.06), ("1.234,5", 1234.5),
    ("1,234.5", 1234.5), ("12.5", 12.5), (42, 42.0), (3.5, 3.5), ("2 850 FCFA", 2850.0),
    ("7,26%", 7.26), ("−3,12", -3.12),
])
def test_parse_number(raw: object, expected: float) -> None:
    assert parse_number(raw) == pytest.approx(expected)


@pytest.mark.parametrize("raw", ["", "-", None, float("nan"), "N/A"])
def test_parse_number_empty(raw: object) -> None:
    assert parse_number(raw) is None
    with pytest.raises(DataValidationError):
        parse_number(raw, allow_empty=False)


@pytest.mark.parametrize("raw", ["abc", "1,2,3", True, float("inf")])
def test_parse_number_invalid(raw: object) -> None:
    with pytest.raises(DataValidationError):
        parse_number(raw)


def test_dates() -> None:
    assert parse_date_value("2024-01-02") == date(2024, 1, 2)
    assert parse_date_value("02/01/2024") == date(2024, 1, 2)
    assert parse_date_value(datetime(2024, 1, 2, 0, 0)) == date(2024, 1, 2)
    with pytest.raises(DataValidationError):
        parse_date_value("2024-02-30")
    assert parse_french_long_date("Dernière mise à jour : Vendredi, 18 décembre, 2026 - 22:45") \
        == date(2026, 12, 18)
    with pytest.raises(DataValidationError):
        parse_french_long_date("demain")
