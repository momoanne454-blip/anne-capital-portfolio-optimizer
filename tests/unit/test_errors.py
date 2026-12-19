from __future__ import annotations

from acpo.core.errors import (
    ACPOError,
    IllConditionedMatrixError,
    InfeasibleProblemError,
    InsufficientDataError,
    NumericalError,
)


def test_infeasible_error_lists_reasons_in_french() -> None:
    err = InfeasibleProblemError("Contraintes incompatibles",
                                 ["5 titres × 15 % max = 75 % < 100 %"])
    assert isinstance(err, ACPOError)
    assert "• 5 titres × 15 % max" in str(err)
    assert str(InfeasibleProblemError("x")) == "x"


def test_error_payloads() -> None:
    e = InsufficientDataError("trop peu", available=10, required=52)
    assert (e.available, e.required) == (10, 52)
    m = IllConditionedMatrixError("mal conditionnée", condition_number=1e12)
    assert isinstance(m, NumericalError) and m.condition_number == 1e12
