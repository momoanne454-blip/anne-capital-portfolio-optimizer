from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from acpo.data.connectors.brvm_site import parse_market_activity
from acpo.persistence.db import SCHEMA_VERSION, Database, _read_sql
from acpo.persistence.repositories import SnapshotRepository, SnapshotRow

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "brvm"


def test_market_activity_parsed_from_real_page() -> None:
    stats, changes = parse_market_activity((FIX / "actions.html").read_bytes())
    assert stats["VALEUR_TRANSACTIONS"] == 7_993_175_419
    assert stats["CAPITALISATION_ACTIONS"] == 18_701_007_074_659
    assert changes == {"BRVM-C": 0.25, "BRVM-30": 0.33, "BRVM-PRES": 0.64}


def test_migration_v1_to_v2_keeps_data(tmp_path: Path) -> None:
    p = tmp_path / "v1.sqlite"
    conn = sqlite3.connect(p)
    conn.executescript("BEGIN;" + _read_sql("schema_v1.sql") + "PRAGMA user_version=1; COMMIT;")
    conn.execute("INSERT INTO app_meta VALUES ('data_mode', 'production')")
    conn.execute("INSERT INTO portfolio(name) VALUES ('Ancien')")
    conn.commit()
    conn.close()
    with Database.open(p) as db:
        assert db.schema_version == SCHEMA_VERSION == 3
        assert db.conn.execute("SELECT name FROM portfolio").fetchone()[0] == "Ancien"
        assert db.conn.execute("SELECT COUNT(*) FROM market_snapshot").fetchone()[0] == 0


def test_snapshot_repository(db: Database) -> None:
    repo = SnapshotRepository(db)
    assert repo.latest_session() is None
    d = date(2026, 12, 18)
    repo.upsert_many([SnapshotRow(d, "indice", "BRVM-C", "BRVM-C", 476.88, None, 0.25, None,
                                  "test"),
                      SnapshotRow(d, "marche", "VALEUR_TRANSACTIONS", "", 1e9, None, None, None,
                                  "test")])
    assert repo.latest_session() == d
    assert [r.code for r in repo.session(d, "indice")] == ["BRVM-C"]
    assert len(repo.session(d)) == 2


@pytest.mark.gui
def test_squarify_fills_area_exactly() -> None:
    from acpo.ui.charts import _squarify

    rects = _squarify([6, 6, 4, 3, 2, 2, 1], 0, 0, 100, 60)
    assert len(rects) == 7
    assert sum(w * h for _, _, w, h in rects) == pytest.approx(6000)
    for x, y, w, h in rects:
        assert x >= -1e-9 and y >= -1e-9 and x + w <= 100 + 1e-9 and y + h <= 60 + 1e-9
    assert _squarify([], 0, 0, 10, 10) == []
