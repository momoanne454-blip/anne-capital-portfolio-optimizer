from __future__ import annotations

import math
from datetime import date

import pytest

from acpo.core.enums import CorporateActionType, Country, Sector, ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import CorporateAction, Dividend, PriceObservation, Security
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    CorporateActionRepository,
    DividendRepository,
    ImportBatchRepository,
    IndexRepository,
    PriceRepository,
    SecurityRepository,
    SourceRepository,
)

V = ValidationStatus.VALIDATED


def _px(sym: str, d: date, close: float, status: ValidationStatus = V,
        volume: float | None = 100.0) -> PriceObservation:
    return PriceObservation(sym, d, close, "test", status, volume=volume)


def test_security_roundtrip_and_survivorship_filter(db_with_securities: Database) -> None:
    repo = SecurityRepository(db_with_securities)
    assert repo.count() == 3
    s = repo.get("TSTA")
    assert s is not None and s.country is Country.CI and s.sector is Sector.FINANCIALS
    assert [x.symbol for x in repo.find(as_of=date(2015, 6, 1))] == ["TSTA", "TSTB", "TSTX"]
    assert [x.symbol for x in repo.find(as_of=date(2021, 1, 1))] == ["TSTA", "TSTB"]
    assert [x.symbol for x in repo.find(as_of=date(2009, 1, 1))] == ["TSTA", "TSTB"]
    assert [x.symbol for x in repo.find(sector=Sector.TELECOMS)] == ["TSTB"]


def test_security_update_and_reject(db_with_securities: Database) -> None:
    repo = SecurityRepository(db_with_securities)
    repo.upsert(Security("TSTA", "Test Alpha (nouveau nom)", Country.CI), "test")
    got = repo.get("TSTA")
    assert got is not None and got.name == "Test Alpha (nouveau nom)"
    repo.set_status("TSTB", ValidationStatus.REJECTED)
    assert "TSTB" not in [s.symbol for s in repo.find()]
    assert "TSTB" in [s.symbol for s in repo.find(include_rejected=True)]
    with pytest.raises(PersistenceError):
        repo.set_status("INCONNU", V)


def test_security_unknown_source_refused(db: Database) -> None:
    with pytest.raises(PersistenceError):
        SecurityRepository(db).upsert(Security("ZZZ", "Z", Country.CI), "source-absente")


def test_prices_frame_keeps_gaps_and_filters_status(db_with_securities: Database) -> None:
    repo = PriceRepository(db_with_securities)
    repo.upsert_many([
        _px("TSTA", date(2024, 1, 2), 1000), _px("TSTA", date(2024, 1, 3), 1010),
        _px("TSTA", date(2024, 1, 4), 1020, ValidationStatus.REJECTED),
        _px("TSTB", date(2024, 1, 3), 500), _px("TSTB", date(2024, 1, 4), 505,
                                                 ValidationStatus.RAW),
    ])
    f = repo.frame(["TSTA", "TSTB"])
    assert list(f.columns) == ["TSTA", "TSTB"]
    assert len(f) == 2                              # rejeté et brut exclus
    assert math.isnan(f.loc["2024-01-02", "TSTB"])  # trou conservé, jamais comblé
    assert f.loc["2024-01-03", "TSTA"] == 1010
    allf = repo.frame(["TSTA", "TSTB"], usable_only=False)
    assert len(allf) == 3
    assert repo.frame(["TSTA"], start=date(2024, 1, 3)).shape == (1, 1)
    st = repo.status_frame(["TSTA"])
    assert st.loc["2024-01-04", "TSTA"] == "rejete"
    with pytest.raises(ValueError):
        repo.frame(["TSTA"], field="inexistant")
    assert repo.frame([]).empty


def test_price_update_is_audited(db_with_securities: Database) -> None:
    repo = PriceRepository(db_with_securities)
    d = date(2024, 1, 2)
    repo.upsert_many([_px("TSTA", d, 1000)])
    repo.upsert_many([_px("TSTA", d, 1000)])        # identique : pas d'audit
    assert repo.audit_trail("TSTA", d) == []
    repo.upsert_many([_px("TSTA", d, 1005)])        # correction
    repo.set_status("TSTA", d, ValidationStatus.CORRECTED)
    assert repo.delete("TSTA", d)
    trail = repo.audit_trail("TSTA", d)
    assert [t["action"] for t in trail] == ["UPDATE", "UPDATE", "DELETE"]
    assert trail[0]["close"] == 1000 and trail[1]["close"] == 1005
    assert repo.get("TSTA", d) is None
    with pytest.raises(PersistenceError):
        repo.set_status("TSTA", d, V)


def test_price_batch_is_atomic(db_with_securities: Database) -> None:
    repo = PriceRepository(db_with_securities)
    with pytest.raises(PersistenceError):
        repo.upsert_many([_px("TSTA", date(2024, 1, 2), 1000),
                          _px("INCONNU", date(2024, 1, 2), 10)])
    assert repo.count() == 0


def test_freshness_states(db_with_securities: Database) -> None:
    repo = PriceRepository(db_with_securities)
    repo.upsert_many([_px("TSTA", date(2024, 1, 10), 1000),
                      _px("TSTB", date(2023, 12, 1), 500, ValidationStatus.ESTIMATED)])
    rows = {r.symbol: r for r in repo.freshness(["TSTA", "TSTB", "TSTX"],
                                                as_of=date(2024, 1, 12), stale_after_days=7)}
    assert rows["TSTA"].state == "à jour" and rows["TSTA"].age_days == 2
    assert rows["TSTB"].state == "ancienne" and rows["TSTB"].n_estimated == 1
    assert rows["TSTX"].state == "manquante" and rows["TSTX"].last_date is None


def test_dividends_and_corporate_actions(db_with_securities: Database) -> None:
    drepo = DividendRepository(db_with_securities)
    drepo.upsert_many([Dividend("TSTA", date(2024, 6, 3), 500, "test", 450,
                                date(2024, 6, 20), 2023, V),
                       Dividend("TSTA", date(2023, 6, 5), 400, "test",
                                status=ValidationStatus.RAW)])
    assert [d.ex_date for d in drepo.find("TSTA")] == [date(2024, 6, 3)]
    assert len(drepo.find("TSTA", usable_only=False)) == 2
    crepo = CorporateActionRepository(db_with_securities)
    crepo.upsert_many([CorporateAction("TSTB", date(2022, 3, 1), CorporateActionType.SPLIT,
                                       "test", 10.0, status=V)])
    (ca,) = crepo.find("TSTB")
    assert ca.ratio == 10.0 and ca.action_type is CorporateActionType.SPLIT


def test_index_series_and_coverage(db: Database) -> None:
    repo = IndexRepository(db)
    assert len(repo.list_indices()) == 3
    repo.upsert_values("BRVM-C", [(date(2024, 1, 2), 220.5, "test", V),
                                  (date(2024, 1, 3), 221.0, "test", V)])
    s = repo.series("BRVM-C")
    assert list(s.to_numpy()) == [220.5, 221.0]
    assert repo.coverage("BRVM-C") == (date(2024, 1, 2), date(2024, 1, 3), 2)
    assert repo.coverage("BRVM-30") == (None, None, 0)
    with pytest.raises(PersistenceError):
        repo.upsert_values("INCONNU", [(date(2024, 1, 2), 1.0, "test", V)])


def test_import_batches_and_sources(db: Database) -> None:
    b = ImportBatchRepository(db)
    bid = b.create("test", "cours.csv", "abc123")
    b.finalize(bid, read=10, accepted=9, rejected=1, report="{}")
    got = b.get(bid)
    assert got is not None and (got.rows_accepted, got.rows_rejected) == (9, 1)
    assert [x.batch_id for x in b.find_by_hash("abc123")] == [bid]
    assert len(b.find()) == 1
    assert SourceRepository(db).require("test").kind == "demo"
    with pytest.raises(PersistenceError):
        SourceRepository(db).require("absente")
