from __future__ import annotations

import zipfile
from datetime import datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

from acpo.core.errors import DataImportError
from acpo.data.importers.prices import (
    list_sheets,
    parse_price_csv_text,
    parse_price_file,
    write_price_template,
)


def test_long_layout_with_aliases() -> None:
    res = parse_price_csv_text("Ticker;Date;Cours de clôture;Volume\n"
                               "tsta;02/01/2024;1 000;150\n\nTSTA;03/01/2024;1 010;0\n")
    assert res.layout == "longue" and len(res.rows) == 2
    r = res.rows[0]
    assert (r.line, r.symbol, r.close, r.volume) == (2, "TSTA", "1 000", "150")
    assert res.rows[1].line == 4


def test_wide_layout_skips_empty_cells() -> None:
    res = parse_price_csv_text("date,TSTA,TSTB\n2024-01-02,1000,\n2024-01-03,1010,500\n")
    assert res.layout == "large"
    assert [(r.symbol, r.close) for r in res.rows] == [("TSTA", "1000"), ("TSTA", "1010"),
                                                       ("TSTB", "500")]


@pytest.mark.parametrize("text,match", [
    ("", "vide"),
    ("symbole;cloture\nA;1\n", "date"),
    ("symbole;date\nA;2024-01-02\n", "cloture"),
    ("date;close;cours\n", "double"),
    ("date\n2024-01-02\n", "Aucune colonne"),
])
def test_structure_errors(text: str, match: str) -> None:
    with pytest.raises(DataImportError, match=match):
        parse_price_csv_text(text)


def _xlsx(path: Path, rows: list[list[object]], sheet: str = "cours") -> Path:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = sheet
    for r in rows:
        ws.append(r)
    wb.save(path)
    return path


def test_xlsx_import_and_sheets(tmp_path: Path) -> None:
    p = _xlsx(tmp_path / "c.xlsx", [["symbole", "date", "cloture"],
                                    ["TSTA", datetime(2024, 1, 2), 1000],
                                    [None, None, None],
                                    ["TSTA", "03/01/2024", 1010.5]])
    assert list_sheets(p) == ["cours"]
    res = parse_price_file(p)
    assert len(res.rows) == 2 and res.rows[1].line == 4
    with pytest.raises(DataImportError, match="Feuille"):
        parse_price_file(p, sheet="absente")


def test_xlsx_safety(tmp_path: Path) -> None:
    with pytest.raises(DataImportError, match="non accepté"):
        parse_price_file(tmp_path / "x.xlsm")
    fake = tmp_path / "faux.xlsx"
    fake.write_bytes(b"pas une archive")
    with pytest.raises(DataImportError):
        parse_price_file(fake)
    macro = tmp_path / "macro.xlsx"
    _xlsx(macro, [["date", "TSTA"]])
    with zipfile.ZipFile(macro, "a") as zf:
        zf.writestr("xl/vbaProject.bin", b"\x00" * 10)
    with pytest.raises(DataImportError, match="macros"):
        parse_price_file(macro)
    bomb = tmp_path / "bombe.xlsx"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<x/>")
        zf.writestr("xl/workbook.xml", b"0" * (50 * 1024 * 1024))
    with pytest.raises(DataImportError, match="compression"):
        parse_price_file(bomb)


def test_csv_safety(tmp_path: Path) -> None:
    z = tmp_path / "x.csv"
    z.write_bytes(b"PK\x03\x04archive")
    with pytest.raises(DataImportError, match="archive"):
        parse_price_file(z)
    e = tmp_path / "e.csv"
    e.write_bytes(b"")
    with pytest.raises(DataImportError, match="vide"):
        parse_price_file(e)
    with pytest.raises(DataImportError, match="pris en charge"):
        parse_price_file(tmp_path / "x.pdf")


def test_templates(tmp_path: Path) -> None:
    csv_t = write_price_template(tmp_path / "modele.csv")
    assert csv_t.read_text(encoding="utf-8").startswith("symbole;date;cloture")
    x = write_price_template(tmp_path / "modele.xlsx")
    assert list_sheets(x) == ["cours", "notice"]
    assert parse_price_file(x).rows == []
