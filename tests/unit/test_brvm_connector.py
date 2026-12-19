"""Tests du connecteur BRVM sur des pages réelles enregistrées (sans réseau)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from acpo.core.enums import Country, Sector
from acpo.core.errors import DataImportError, DataValidationError
from acpo.data.connectors import brvm_site
from acpo.data.connectors.brvm_site import (
    country_from_official_name,
    fetch_snapshot,
    parse_index_values,
    parse_quotes_page,
)

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "brvm"


def recorded_fetch(url: str) -> bytes:
    path = url.replace(brvm_site.BASE_URL, "")
    if path == brvm_site.QUOTES_PATH:
        return (FIX / "actions.html").read_bytes()
    return (FIX / f"sect_{path.rsplit('/', 1)[1]}.html").read_bytes()


def test_parse_main_page() -> None:
    session, rows = parse_quotes_page((FIX / "actions.html").read_bytes())
    assert session == date(2026, 12, 18)
    assert len(rows) == 48
    bbgc = next(r for r in rows if r.symbol == "BBGC")
    assert (bbgc.previous_close, bbgc.open, bbgc.close, bbgc.volume) == (7995, 8000, 7995, 3662)
    assert bbgc.change_pct == pytest.approx(-0.06)


def test_snapshot_sectors_countries_indices() -> None:
    snap = fetch_snapshot(recorded_fetch)
    assert snap.warnings == []
    secs = {s.symbol: s for s in snap.securities()}
    assert len(secs) == 48 and all(s.sector is not None for s in secs.values())
    assert secs["SNTS"].country is Country.SN and secs["SNTS"].sector is Sector.TELECOMS
    assert secs["ONTBF"].country is Country.BF
    assert secs["ETIT"].country is Country.TG
    assert secs["CIEC"].sector is Sector.UTILITIES
    assert set(snap.indices) == {"BRVM-C", "BRVM-30", "BRVM-PRES"}
    assert snap.indices["BRVM-C"] == pytest.approx(476.88)
    obs = snap.price_observations()
    assert len(obs) == 48 and all(o.source_id == "brvm.org" for o in obs)


def test_country_from_name() -> None:
    assert country_from_official_name("ERIUM COTE D’IVOIRE") is Country.CI
    assert country_from_official_name("LOTERIE NATIONALE DU BENIN") is Country.BJ
    with pytest.raises(DataValidationError):
        country_from_official_name("SOCIETE SANS PAYS")


def test_structure_change_detected() -> None:
    html = (FIX / "actions.html").read_text(encoding="utf-8").replace(
        "Cours Clôture (FCFA)", "Dernier cours")
    with pytest.raises(DataImportError, match="modifiée"):
        parse_quotes_page(html)
    with pytest.raises(DataImportError, match="introuvable"):
        parse_quotes_page("<html><body><p>maintenance</p></body></html>")
    assert parse_index_values("<table><tr><td>BRVM-C</td><td>-</td></tr></table>") == {}
