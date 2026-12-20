"""Tests de sécurité : chacun rejoue une attaque trouvée lors de l'audit."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook, load_workbook

from acpo.core.config import RiskFreeRate, Settings
from acpo.core.enums import DataMode
from acpo.core.errors import DataImportError, PersistenceError
from acpo.data.connectors import base
from acpo.persistence.backup import backup, restore
from acpo.persistence.db import Database
from acpo.reporting.excel import neutralize_formulas, write_excel
from acpo.services.demo_data import generate_demo_data
from acpo.services.report_service import ReportRequest, build_report

PAYLOAD = '=HYPERLINK("http://attaquant.example/x","Cliquer ici")'


def test_neutralize_keeps_only_trusted_formulas() -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"], ws["A2"], ws["A3"], ws["A4"] = PAYLOAD, "@SUM(1)", "Banque", "=SUM(B1:B2)"
    assert neutralize_formulas(wb, {(ws.title, "A4")}) == 2
    assert ws["A1"].data_type == "s" and ws["A1"].value == PAYLOAD
    assert ws["A4"].data_type == "f"


def test_excel_report_does_not_execute_injected_names(tmp_path: Path) -> None:
    """Un nom de société piégé (import, site BRVM) ne devient pas une formule."""
    db = Database.open(tmp_path / "d.sqlite", DataMode.DEMO)
    generate_demo_data(db, end=date(2026, 12, 18))
    db.conn.execute("UPDATE security SET name = ? WHERE symbol = 'DMBNK'", (PAYLOAD,))
    s = replace(Settings(), data_mode=DataMode.DEMO,
                risk_free=RiskFreeRate(0.045, date(2026, 12, 1), "Taux FICTIF"))
    w = {"DMBNK": 0.4, "DMTEL": 0.3, "DMAGR": 0.3}
    b = build_report(db, s, ReportRequest(w, PAYLOAD, PAYLOAD, capital=1e7))
    out = write_excel(b, tmp_path / "r.xlsx")
    formulas = [(ws.title, c.value) for ws in load_workbook(out).worksheets
                for row in ws.iter_rows() for c in row if c.data_type == "f"]
    assert formulas and all(str(v).startswith("=SUM(") and t == "Allocation"
                            for t, v in formulas)
    db.close()


def test_restore_rejects_backup_with_planted_trigger(db: Database, tmp_path: Path) -> None:
    """Un déclencheur ajouté dans une sauvegarde piégée ne doit jamais être restauré."""
    bak = backup(db, tmp_path / "b")
    conn = sqlite3.connect(bak)
    conn.execute("CREATE TRIGGER evil AFTER INSERT ON price_obs BEGIN "
                 "UPDATE price_obs SET close = close * 2; END")
    conn.commit()
    conn.close()
    with pytest.raises(PersistenceError, match="evil"):
        restore(bak, db, tmp_path / "s")
    assert not db.conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'evil'").fetchone()


def test_restore_rejects_tampered_audit_trigger(db: Database, tmp_path: Path) -> None:
    bak = backup(db, tmp_path / "b")
    conn = sqlite3.connect(bak)
    conn.executescript("DROP TRIGGER trg_price_obs_delete; CREATE TRIGGER trg_price_obs_delete "
                       "AFTER DELETE ON price_obs BEGIN SELECT 1; END;")
    conn.close()
    with pytest.raises(PersistenceError, match="modifié"):
        restore(bak, db, tmp_path / "s")


@pytest.mark.parametrize("url", ["http://www.brvm.org/fr", "file:///etc/passwd",
                                 "ftp://www.brvm.org/x"])
def test_fetcher_refuses_non_https(url: str) -> None:
    with pytest.raises(DataImportError, match="HTTPS"):
        base.PoliteFetcher(min_interval_s=0)(url)


def test_fetcher_refuses_redirect_off_host(monkeypatch: pytest.MonkeyPatch) -> None:
    class Resp:
        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: Any) -> None:
            return None

        def geturl(self) -> str:
            return "http://www.brvm.org/fr"   # rétrogradation en HTTP

        def read(self, n: int) -> bytes:
            return b"<html></html>"

    monkeypatch.setattr(base.urllib.request, "urlopen", lambda *a, **k: Resp())
    with pytest.raises(DataImportError, match=r"HTTPS|Redirection"):
        base.PoliteFetcher(min_interval_s=0)("https://www.brvm.org/fr")
