from __future__ import annotations

from datetime import date

from acpo.core.enums import ValidationStatus
from acpo.data.importers.prices import RawPriceRow
from acpo.data.validation import ValidationRules, validate_price_rows

KNOWN = {"TSTA", "TSTB"}
TODAY = date(2024, 6, 30)


def R(line: int, sym: str, d: str, close: object, **kw: object) -> RawPriceRow:  # noqa: N802
    return RawPriceRow(line, sym, d, close, **kw)  # type: ignore[arg-type]


def test_hard_rejections() -> None:
    rep = validate_price_rows([
        R(2, "", "2024-01-02", 10),
        R(3, "TSTA", "2024-13-02", 10),
        R(4, "TSTA", "2024-01-02", -5),
        R(5, "INCONNU", "2024-01-02", 10),
        R(6, "TSTA", "2030-01-02", 10),
        R(7, "TSTA", "2024-01-03", 10, high=9, low=8),
    ], source_id="s", known_symbols=KNOWN, today=TODAY)
    assert rep.accepted == []
    assert [i.line for i in rep.rejected] == [2, 3, 4, 5, 6, 7]


def test_duplicates() -> None:
    rep = validate_price_rows([
        R(2, "TSTA", "2024-01-02", 100), R(3, "TSTA", "02/01/2024", 100),   # identique
        R(4, "TSTB", "2024-01-02", 50), R(5, "TSTB", "2024-01-02", 51),     # contradictoire
    ], source_id="s", known_symbols=KNOWN, today=TODAY)
    assert rep.duplicates_merged == 1
    assert [o.symbol for o in rep.accepted] == ["TSTA"]
    assert sorted(i.line for i in rep.rejected) == [4, 5]


def test_soft_flags_and_statuses() -> None:
    rules = ValidationRules(daily_price_limit=0.075)
    rep = validate_price_rows([
        R(2, "TSTA", "2024-01-02", 1000),
        R(3, "TSTA", "2024-01-03", 1050),                # +5 % : ok
        R(4, "TSTA", "2024-01-04", 1200),                # +14 % > limite
        R(5, "TSTA", "2024-01-06", 1200),                # samedi
        R(6, "TSTB", "2024-01-03", 500, volume=100, value=50000),   # cohérent
        R(7, "TSTB", "2024-01-04", 500, volume=100, value=99000),   # incohérent
        R(8, "TSTB", "2024-01-05", 500, volume=0, value=10),        # volume nul
    ], source_id="s", known_symbols=KNOWN, today=TODAY, rules=rules,
        previous_close={"TSTB": (date(2023, 12, 29), 495.0)})
    status = {(o.symbol, o.obs_date.day): o.status for o in rep.accepted}
    V, RAW = ValidationStatus.VALIDATED, ValidationStatus.RAW  # noqa: N806
    assert status == {("TSTA", 2): V, ("TSTA", 3): V, ("TSTA", 4): RAW, ("TSTA", 6): RAW,
                      ("TSTB", 3): V, ("TSTB", 4): RAW, ("TSTB", 5): RAW}
    msgs = " ".join(str(w) for w in rep.warnings)
    assert "limite réglementaire" in msgs and "samedi" in msgs and "volume nul" in msgs
    assert (rep.n_validated, rep.n_flagged) == (3, 4)
    assert "7 ligne(s) acceptée(s)" in rep.summary()


def test_jump_without_price_limit_uses_threshold() -> None:
    rep = validate_price_rows([R(2, "TSTA", "2024-01-02", 100), R(3, "TSTA", "2024-01-03", 1000)],
                              source_id="s", known_symbols=KNOWN, today=TODAY)
    assert rep.accepted[1].status is ValidationStatus.RAW
    assert "opération sur titre" in str(rep.warnings[0])
