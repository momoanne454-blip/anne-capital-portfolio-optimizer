from __future__ import annotations

from datetime import date
from pathlib import Path

from acpo.core.config import MarketRules, Settings
from acpo.core.enums import ValidationStatus
from acpo.data.importers.prices import RawPriceRow
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    ImportBatchRepository,
    IndexRepository,
    PriceRepository,
    SecurityRepository,
)
from acpo.services.market_data_service import add_manual_prices, import_price_file, sync_brvm
from tests.unit.test_brvm_connector import recorded_fetch

TODAY = date(2026, 12, 19)


def test_import_file_end_to_end(db_with_securities: Database, tmp_path: Path) -> None:
    f = tmp_path / "hist.csv"
    f.write_text("symbole;date;cloture;volume\n"
                 "TSTA;2024-01-02;1000;10\nTSTA;2024-01-03;1010;5\n"
                 "TSTA;2024-01-04;2000;5\n"          # saut → à contrôler
                 "INCONNU;2024-01-02;5;1\n", encoding="utf-8")
    settings = Settings(market=MarketRules(0.075, "Règlement (test)"))
    rep = import_price_file(db_with_securities, f, source_name="Fichier test",
                            settings=settings, today=TODAY)
    assert (rep.stored, len(rep.validation.rejected), rep.validation.n_flagged) == (3, 1, 1)
    frame = PriceRepository(db_with_securities).frame(["TSTA"])
    assert len(frame) == 2                                 # la ligne « brut » est exclue
    rep2 = import_price_file(db_with_securities, f, source_name="Fichier test",
                             settings=settings, today=TODAY)
    assert rep2.already_imported and "déjà été importé" in rep2.summary()
    batch = ImportBatchRepository(db_with_securities).get(rep.batch_id)
    assert batch is not None and "INCONNU" in batch.report


def test_first_variation_checked_against_database(db_with_securities: Database) -> None:
    s = Settings(market=MarketRules(0.075, "test"))
    add_manual_prices(db_with_securities, [RawPriceRow(1, "TSTB", "2024-01-02", 500)],
                      settings=s, today=TODAY)
    rep = add_manual_prices(db_with_securities, [RawPriceRow(1, "TSTB", "2024-01-03", 600)],
                            settings=s, today=TODAY, comment="test")
    assert rep.validation.accepted[0].status is ValidationStatus.RAW


def test_sync_brvm_from_recorded_pages(db: Database) -> None:
    rep = sync_brvm(db, settings=Settings(), today=TODAY, fetch=recorded_fetch)
    assert rep.session_date == date(2026, 12, 18)
    assert len(rep.new_securities) == 48 and rep.changed_securities == []
    assert SecurityRepository(db).count() == 48
    assert rep.prices is not None and len(rep.prices.accepted) == 48
    assert PriceRepository(db).count() == 48
    assert sorted(rep.indices_stored) == ["BRVM-30", "BRVM-C", "BRVM-PRES"]
    assert IndexRepository(db).coverage("BRVM-C")[2] == 1
    # Deuxième synchronisation : rien de nouveau, statut des titres conservé.
    SecurityRepository(db).set_status("SNTS", ValidationStatus.VALIDATED)
    rep2 = sync_brvm(db, settings=Settings(), today=TODAY, fetch=recorded_fetch)
    assert rep2.new_securities == [] and rep2.changed_securities == []
    snts = SecurityRepository(db).get("SNTS")
    assert snts is not None and snts.status is ValidationStatus.VALIDATED
    assert "Séance BRVM du 18/12/2026" in rep2.summary()


def test_sync_stores_session_snapshot(db: Database) -> None:
    from acpo.persistence.repositories import SnapshotRepository

    sync_brvm(db, settings=Settings(), today=TODAY, fetch=recorded_fetch)
    repo = SnapshotRepository(db)
    d = repo.latest_session()
    assert d == date(2026, 12, 18)
    actions = repo.session(d, "action")
    assert len(actions) == 48
    bbgc = next(r for r in actions if r.code == "BBGC")
    assert (bbgc.previous_value, bbgc.value, bbgc.change_pct) == (7995, 7995, -0.06)
    assert {r.code for r in repo.session(d, "indice")} == {"BRVM-C", "BRVM-30", "BRVM-PRES"}
    assert {r.code for r in repo.session(d, "marche")} == {
        "VALEUR_TRANSACTIONS", "CAPITALISATION_ACTIONS", "CAPITALISATION_OBLIGATIONS"}
