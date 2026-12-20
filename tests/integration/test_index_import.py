"""Import d'un fichier mêlant cours d'actions et valeurs d'indices BRVM."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from acpo.core.config import Settings
from acpo.persistence.db import Database
from acpo.persistence.repositories import IndexRepository, PriceRepository
from acpo.services.market_data_service import import_price_file


def test_index_rows_feed_index_history(db_with_securities: Database, tmp_path: Path) -> None:
    codes = {c for c, _, _ in IndexRepository(db_with_securities).list_indices()}
    assert {"BRVM-C", "BRVM-30", "BRVM-PRES"} <= codes
    f = tmp_path / "h.csv"
    f.write_text("symbole,date,cloture,ouverture,plus_haut,plus_bas,volume,valeur\n"
                 "TSTA,2026-12-17,1000,,,,10,10000\n"
                 "TSTA,2026-12-18,1010,,,,5,5050\n"
                 "BRVM-C,2026-12-17,475.69,,,,,\n"
                 "BRVM-C,2026-12-18,476.88,,,,,\n"
                 "BRVM-30,2026-12-18,-3,,,,,\n", encoding="utf-8")
    rep = import_price_file(db_with_securities, f, source_name="Test", settings=Settings(),
                            today=date(2026, 12, 20))
    assert rep.stored == 2
    assert rep.indices_stored == {"BRVM-C": 2}
    assert len(rep.index_rejected) == 1          # valeur négative refusée
    s = IndexRepository(db_with_securities).series("BRVM-C")
    assert list(s.round(2)) == [475.69, 476.88]
    assert "BRVM-C" not in PriceRepository(db_with_securities).frame(["BRVM-C"]).columns \
        or PriceRepository(db_with_securities).frame(["BRVM-C"]).empty
    assert "Indices : BRVM-C (2 valeurs)" in rep.summary()
