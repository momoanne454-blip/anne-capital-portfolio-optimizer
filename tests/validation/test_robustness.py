"""Phase 11 — robustesse des imports : fichiers malformés, hostiles ou aléatoires.

Exigence : aucun plantage, aucune donnée stockée, une erreur métier explicite."""

from __future__ import annotations

import io
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import Workbook

from acpo.core.config import MarketRules, Settings
from acpo.core.errors import ACPOError
from acpo.data.importers.prices import parse_price_file
from acpo.persistence.db import Database
from acpo.persistence.repositories import PriceRepository
from acpo.services.market_data_service import import_price_file


def _xlsx_bytes(extra: dict[str, bytes] | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["symbole", "date", "cloture"])
    ws.append(["TSTA", "2024-01-02", 1000])
    buf = io.BytesIO()
    wb.save(buf)
    if not extra:
        return buf.getvalue()
    src = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for item in src.infolist():
            z.writestr(item, src.read(item.filename))
        for name, data in extra.items():
            z.writestr(name, data)
    return out.getvalue()


CASES = {
    "vide.csv": b"",
    "binaire.csv": b"\x00\x01\x02symbole;date\x00",
    "zip_deguise.csv": _xlsx_bytes(),
    "aleatoire.xlsx": np.random.default_rng(0).bytes(4096),
    "tronque.xlsx": _xlsx_bytes()[:700],
    "macros.xlsx": _xlsx_bytes({"xl/vbaProject.bin": b"\x00" * 64}),
    "bombe.xlsx": _xlsx_bytes({"xl/bomb.xml": b"0" * 30_000_000}),
    "entete_absent.csv": b"a;b;c\n1;2;3\n",
    "encodage.csv": "symbole;date;cloture\nTSTA;2024-01-02;1000\n".encode("utf-16"),
    "texte.pdf": b"%PDF-1.4 pas un fichier de cours",
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_malformed_files_raise_business_errors(tmp_path: Path, name: str) -> None:
    p = tmp_path / name
    p.write_bytes(CASES[name])
    try:
        parsed = parse_price_file(p)
    except ACPOError as exc:
        assert str(exc)          # message explicite
        return
    # Fichier lisible mais sans ligne exploitable : aucune ligne acceptée en silence.
    assert not parsed.rows and parsed.errors


@pytest.mark.parametrize("seed", range(20))
def test_random_csv_never_stores_invalid_prices(db_with_securities: Database, tmp_path: Path,
                                                seed: int) -> None:
    """Contenu aléatoire importé jusqu'à la base : aucune exception non métier, et toute
    valeur stockée est un cours positif daté, pour un titre connu du référentiel."""
    rng = np.random.default_rng(seed)
    alphabet = [*list("TSAB;,.\n\t0123456789-/ "), "é", "€", '"']
    text = "symbole;date;cloture\n" + "".join(rng.choice(alphabet, 600))
    text += "\nTSTA;2024-01-02;1000\n"
    p = tmp_path / "x.csv"
    p.write_text(text, encoding="utf-8")
    settings = Settings(market=MarketRules(0.075, "test"))
    try:
        import_price_file(db_with_securities, p, source_name="Fuzz", settings=settings,
                          today=date(2026, 12, 19))
    except ACPOError:
        return
    frame = PriceRepository(db_with_securities).frame(["TSTA", "TSTB"])
    vals = frame.to_numpy(dtype=float)
    assert (vals[~np.isnan(vals)] > 0).all()
    assert isinstance(frame.index, pd.DatetimeIndex)
