from __future__ import annotations

from datetime import date
from importlib import resources
from pathlib import Path

import pytest

from acpo.core.enums import Country, Sector
from acpo.core.errors import DataImportError
from acpo.data.referential import (
    parse_country,
    parse_referential_csv,
    parse_referential_file,
    parse_sector,
)
from acpo.persistence.db import Database
from acpo.persistence.repositories import ImportBatchRepository, SecurityRepository
from acpo.services.referential_service import load_referential

# Sociétés FICTIVES (symboles inexistants) — uniquement pour tester l'analyseur.
GOOD = """symbole;nom;pays;secteur;isin;date_introduction;date_radiation
tsta;Test Alpha SA;Côte d'Ivoire;Services financiers;US0378331005;04/01/2010;
TSTB;Test Beta SA;SN;TEL;;;
TSTX;Test Radiée SA;Burkina Faso;industriels;;2005-01-03;2019-12-31
"""


def test_template_ships_empty() -> None:
    tpl = resources.files("acpo.resources.referential").joinpath("modele_referentiel_brvm.csv")
    lines = tpl.read_text(encoding="utf-8").strip().splitlines()
    assert lines == ["symbole;nom;pays;secteur;isin;date_introduction;date_radiation"]


def test_parse_good_file() -> None:
    res = parse_referential_csv(GOOD)
    assert res.ok and res.rows_read == 3
    a, b, x = res.securities
    assert a.symbol == "TSTA" and a.country is Country.CI and a.sector is Sector.FINANCIALS
    assert a.listing_date == date(2010, 1, 4)
    assert b.sector is Sector.TELECOMS
    assert x.delisting_date == date(2019, 12, 31)


def test_parse_reports_line_errors() -> None:
    text = ("symbole,nom,pays,secteur,isin\n"
            "AAA,Société A,Ghana,,\n"           # hors UEMOA
            "BBB,Société B,CI,Pétrochimie,\n"   # secteur inconnu
            "CCC,Société C,CI,,US0378331006\n"  # ISIN invalide
            "DDD,Société D,CI,,\n"
            "DDD,Doublon,CI,,\n")
    res = parse_referential_csv(text)
    assert [s.symbol for s in res.securities] == ["DDD"]
    assert len(res.errors) == 4
    assert res.errors[0].startswith("ligne 2 :") and "Ghana" in res.errors[0]
    assert "double" in res.errors[3]


@pytest.mark.parametrize("text,match", [
    ("", "vide"),
    ("nom;pays\nX;CI\n", "symbole"),
])
def test_parse_structural_errors(text: str, match: str) -> None:
    with pytest.raises(DataImportError, match=match):
        parse_referential_csv(text)


def test_file_safety(tmp_path: Path) -> None:
    binary = tmp_path / "x.csv"
    binary.write_bytes(b"PK\x03\x04\x00\x00binaire")
    with pytest.raises(DataImportError, match="binaire"):
        parse_referential_file(binary)
    with pytest.raises(DataImportError, match="introuvable"):
        parse_referential_file(tmp_path / "absent.csv")
    cp = tmp_path / "cp1252.csv"
    cp.write_bytes(GOOD.encode("cp1252"))
    assert parse_referential_file(cp).ok


def test_label_normalisation() -> None:
    assert parse_country("cote d’ivoire") is Country.CI
    assert parse_country("GUINÉE-BISSAU") is Country.GW
    assert parse_sector("Consommation de base") is Sector.CONSUMER_STAPLES
    assert parse_sector("ÉNERGIE") is Sector.ENERGY
    assert parse_sector("") is None


def test_load_referential_strict_and_lenient(db: Database, tmp_path: Path) -> None:
    f = tmp_path / "ref.csv"
    f.write_text(GOOD + "BAD;Mauvaise;Ghana;;;;\n", encoding="utf-8")
    rep = load_referential(db, f, source_name="Fichier test", source_url=None,
                           as_of=date(2026, 12, 1))
    assert (rep.accepted, rep.rejected) == (0, 4)       # strict : rien n'est chargé
    assert SecurityRepository(db).count() == 0
    rep2 = load_referential(db, f, source_name="Fichier test", source_url=None,
                            as_of=date(2026, 12, 1), strict=False)
    assert rep2.already_imported and (rep2.accepted, rep2.rejected) == (3, 1)
    assert SecurityRepository(db).count() == 3
    batch = ImportBatchRepository(db).get(rep2.batch_id)
    assert batch is not None and "Ghana" in batch.report
