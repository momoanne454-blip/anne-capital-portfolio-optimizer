from __future__ import annotations

from acpo.core.enums import Country, Frequency, Sector, SolverStatus, ValidationStatus


def test_daily_frequency_has_no_assumed_periods() -> None:
    assert Frequency.DAILY.nominal_periods_per_year is None
    assert Frequency.WEEKLY.nominal_periods_per_year == 52
    assert Frequency.MONTHLY.nominal_periods_per_year == 12


def test_only_optimal_status_is_optimal() -> None:
    assert [s for s in SolverStatus if s.is_optimal] == [SolverStatus.OPTIMAL]
    assert all(s.label for s in SolverStatus)


def test_rejected_and_raw_not_usable() -> None:
    assert not ValidationStatus.REJECTED.usable
    assert not ValidationStatus.RAW.usable
    assert ValidationStatus.ESTIMATED.usable


def test_uemoa_has_eight_members_and_labels() -> None:
    assert len(Country) == 8
    assert Country.CI.label == "Côte d'Ivoire"
    assert all(s.label for s in Sector)
