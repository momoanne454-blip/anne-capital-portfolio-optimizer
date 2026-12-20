from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from acpo.core.enums import DataMode, ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import PriceObservation
from acpo.persistence.backup import backup, list_backups, restore
from acpo.persistence.db import Database
from acpo.persistence.repositories import PriceRepository


def test_backup_restore_roundtrip(db_with_securities: Database, tmp_path: Path) -> None:
    prices = PriceRepository(db_with_securities)
    prices.upsert_many([PriceObservation("TSTA", date(2024, 1, 2), 1000, "test",
                                         ValidationStatus.VALIDATED)])
    bdir = tmp_path / "backups"
    saved = backup(db_with_securities, bdir)
    assert saved.exists() and list_backups(bdir) == [saved]

    prices.delete("TSTA", date(2024, 1, 2))          # modification après sauvegarde
    assert prices.count() == 0
    safety = restore(saved, db_with_securities, tmp_path / "securite")
    assert safety.exists()
    assert prices.count() == 1
    assert db_with_securities.integrity_check() == []


def test_backup_rotation(db: Database, tmp_path: Path) -> None:
    for _ in range(5):
        backup(db, tmp_path, keep=3)
    assert len(list_backups(tmp_path)) == 3


def test_restore_rejects_corrupted_and_foreign_files(db: Database, tmp_path: Path) -> None:
    bad = tmp_path / "pas_une_base.sqlite"
    bad.write_bytes(b"ceci n'est pas une base SQLite" * 100)
    with pytest.raises(PersistenceError):
        restore(bad, db, tmp_path / "s")


def test_restore_refuses_demo_into_production(db: Database, tmp_path: Path) -> None:
    with Database.open(tmp_path / "demo.sqlite", DataMode.DEMO) as demo:
        demo_backup = backup(demo, tmp_path / "b")
    assert "DEMO" in demo_backup.name
    with pytest.raises(PersistenceError, match="incompatible"):
        restore(demo_backup, db, tmp_path / "s")


def test_auto_backup_at_most_once_per_interval(tmp_path: Path) -> None:
    import os

    from acpo.persistence.backup import auto_backup, list_backups
    from acpo.persistence.db import Database

    with Database.open(tmp_path / "a.sqlite") as db:
        first = auto_backup(db, tmp_path / "bk")
        assert first is not None
        assert auto_backup(db, tmp_path / "bk") is None          # moins de 24 h
        old = first.stat().st_mtime - 2 * 86400
        os.utime(first, (old, old))
        assert auto_backup(db, tmp_path / "bk") is not None      # plus de 24 h
        assert len(list_backups(tmp_path / "bk")) == 2
