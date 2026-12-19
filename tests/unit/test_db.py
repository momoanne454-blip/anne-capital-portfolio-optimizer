from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from acpo.core.enums import DataMode
from acpo.core.errors import PersistenceError
from acpo.persistence.db import SCHEMA_VERSION, Database


def test_new_database_is_migrated_and_seeded(db: Database) -> None:
    assert db.schema_version == SCHEMA_VERSION
    assert db.meta("data_mode") == "production"
    n_countries = db.conn.execute("SELECT COUNT(*) FROM country").fetchone()[0]
    n_sectors = db.conn.execute("SELECT COUNT(*) FROM sector").fetchone()[0]
    codes = {r[0] for r in db.conn.execute("SELECT code FROM market_index")}
    assert (n_countries, n_sectors) == (8, 7)
    assert codes == {"BRVM-C", "BRVM-30", "BRVM-PRES"}
    assert db.integrity_check() == []
    # Aucune donnée de marché n'est pré-chargée.
    for table in ("security", "price_obs", "dividend", "index_obs", "market_cap_obs"):
        assert db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_reopen_is_idempotent(tmp_path: Path) -> None:
    p = tmp_path / "a.sqlite"
    Database.open(p).close()
    with Database.open(p) as db:
        assert db.schema_version == SCHEMA_VERSION
        assert db.conn.execute("SELECT COUNT(*) FROM country").fetchone()[0] == 8


def test_demo_and_production_cannot_be_mixed(tmp_path: Path) -> None:
    demo = tmp_path / "demo.sqlite"
    Database.open(demo, DataMode.DEMO).close()
    with pytest.raises(PersistenceError, match="mélange"):
        Database.open(demo, DataMode.PRODUCTION)
    prod = tmp_path / "prod.sqlite"
    Database.open(prod).close()
    with pytest.raises(PersistenceError):
        Database.open(prod, DataMode.DEMO)


def test_newer_schema_refused(tmp_path: Path) -> None:
    p = tmp_path / "future.sqlite"
    conn = sqlite3.connect(p)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    conn.close()
    with pytest.raises(PersistenceError, match="plus récent"):
        Database.open(p)


def test_missing_file_without_create(tmp_path: Path) -> None:
    with pytest.raises(PersistenceError, match="introuvable"):
        Database.open(tmp_path / "absent.sqlite", create=False)


def test_transaction_rollback(db: Database) -> None:
    with pytest.raises(RuntimeError), db.transaction() as c:
        c.execute("INSERT INTO portfolio(name) VALUES ('P1')")
        raise RuntimeError("échec")
    assert db.conn.execute("SELECT COUNT(*) FROM portfolio").fetchone()[0] == 0


def test_schema_constraints_enforced(db: Database) -> None:
    with pytest.raises(sqlite3.IntegrityError):   # cours ≤ 0
        db.conn.execute("INSERT INTO price_obs(symbol, obs_date, close, source_id, status) "
                        "VALUES ('XX', '2024-01-02', 100, 'test', 'valide')")  # titre inconnu
    with pytest.raises(sqlite3.IntegrityError):   # date invalide
        db.conn.execute("INSERT INTO security(symbol, name, country_code, status, source_id, "
                        "listing_date) VALUES ('A', 'A', 'CI', 'brut', 'test', '2024-13-45')")
    with pytest.raises(sqlite3.IntegrityError):   # pays hors UEMOA
        db.conn.execute("INSERT INTO security(symbol, name, country_code, status, source_id) "
                        "VALUES ('A', 'A', 'FR', 'brut', 'test')")


def test_in_memory_database() -> None:
    with Database.open(":memory:") as db:
        assert db.path is None and db.schema_version == SCHEMA_VERSION


@pytest.mark.parametrize("bad_date", ["2024-13-45", "2024-02-30", "02/01/2024", "2024-1-2", ""])
def test_invalid_dates_rejected_even_on_not_null_columns(db: Database, bad_date: str) -> None:
    db.conn.execute("INSERT INTO security(symbol, name, country_code, status, source_id) "
                    "VALUES ('A', 'A', 'CI', 'brut', 'test')")
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO price_obs(symbol, obs_date, close, source_id, status) "
                        "VALUES ('A', ?, 100, 'test', 'valide')", (bad_date,))


def test_v3_migration_keeps_v1_portfolio_rows(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import sqlite3

    from acpo.persistence import db as dbmod

    path = tmp_path / "v2.sqlite"
    old = dbmod.MIGRATIONS
    dbmod.MIGRATIONS = old[:2]
    try:
        dbmod.SCHEMA_VERSION = 2
        Database.open(path).close()
    finally:
        dbmod.MIGRATIONS, dbmod.SCHEMA_VERSION = old, len(old)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO portfolio(name) VALUES ('Ancien')")
    conn.execute("INSERT INTO portfolio_transaction(portfolio_id, trade_date, tx_type, amount) "
                 "VALUES (1, '2024-01-02', 'apport', 1000)")
    conn.commit()
    conn.close()
    db = Database.open(path)
    assert db.schema_version == SCHEMA_VERSION
    rows = db.conn.execute("SELECT kind, amount FROM portfolio_txn").fetchall()
    assert [tuple(r) for r in rows] == [("depot", 1000.0)]
    db.close()
