from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def acpo_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Répertoire de données isolé pour chaque test."""
    home = tmp_path / "acpo_home"
    monkeypatch.setenv("ACPO_HOME", str(home))
    return home


from collections.abc import Iterator  # noqa: E402

from acpo.core.enums import Country, Sector, ValidationStatus  # noqa: E402
from acpo.core.models import DataSource, Security  # noqa: E402
from acpo.persistence.db import Database  # noqa: E402
from acpo.persistence.repositories import SecurityRepository, SourceRepository  # noqa: E402

# Titres FICTIFS pour les tests : symboles volontairement inexistants à la BRVM.
TEST_SOURCE = DataSource("test", "Jeu de test synthétique", "demo")


@pytest.fixture
def db(tmp_path: Path) -> Iterator[Database]:
    database = Database.open(tmp_path / "test.sqlite")
    SourceRepository(database).upsert(TEST_SOURCE)
    yield database
    database.close()


@pytest.fixture
def db_with_securities(db: Database) -> Database:
    SecurityRepository(db).upsert_many([
        Security("TSTA", "Test Alpha SA", Country.CI, Sector.FINANCIALS,
                 status=ValidationStatus.VALIDATED),
        Security("TSTB", "Test Beta SA", Country.SN, Sector.TELECOMS,
                 status=ValidationStatus.VALIDATED),
        Security("TSTX", "Test Radiée SA", Country.BF, Sector.INDUSTRIALS,
                 listing_date=date(2010, 1, 4), delisting_date=date(2020, 1, 2),
                 status=ValidationStatus.VALIDATED),
    ], TEST_SOURCE.source_id)
    return db
