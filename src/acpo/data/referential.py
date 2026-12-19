"""Lecture et validation d'un fichier de référentiel des sociétés cotées (CSV).

Le référentiel n'est jamais saisi de mémoire dans le code : il est chargé
depuis un fichier dont la source est tracée (liste officielle BRVM, etc.).

Colonnes attendues (séparateur « ; » ou « , », en-tête obligatoire) :
    symbole ; nom ; pays ; secteur ; isin ; date_introduction ; date_radiation

``pays`` : code ISO (CI, SN…) ou libellé (Côte d'Ivoire…).
``secteur`` : code ACPO (CB, CD, EN, IN, SF, SP, TEL) ou libellé BRVM.
Dates au format AAAA-MM-JJ ou JJ/MM/AAAA. Colonnes facultatives : isin, dates.
"""

from __future__ import annotations

import csv
import io
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from acpo.core.enums import Country, Sector, ValidationStatus
from acpo.core.errors import DataImportError, DataValidationError
from acpo.core.models import Security

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
REQUIRED_COLUMNS = ("symbole", "nom", "pays")
OPTIONAL_COLUMNS = ("secteur", "isin", "date_introduction", "date_radiation")
_ALIASES = {
    "symbol": "symbole", "ticker": "symbole", "code": "symbole",
    "societe": "nom", "name": "nom", "raison_sociale": "nom",
    "country": "pays", "sector": "secteur", "secteur_activite": "secteur",
    "listing_date": "date_introduction", "delisting_date": "date_radiation",
}


def _norm(text: str) -> str:
    t = text.replace("'", " ").replace("’", " ").replace("-", " ")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    return " ".join(t.lower().split())


_COUNTRY = {_norm(c.label): c for c in Country} | {c.value.lower(): c for c in Country}
_SECTOR = ({_norm(s.label): s for s in Sector} | {s.value.lower(): s for s in Sector}
           | {"energie": Sector.ENERGY, "telecommunication": Sector.TELECOMS,
              "industriel": Sector.INDUSTRIALS, "service financier": Sector.FINANCIALS,
              "service public": Sector.UTILITIES})


def parse_country(value: str) -> Country:
    c = _COUNTRY.get(_norm(value))
    if c is None:
        raise DataValidationError(f"Pays inconnu ou hors UEMOA : « {value} ».")
    return c


def parse_sector(value: str) -> Sector | None:
    if not value.strip():
        return None
    s = _SECTOR.get(_norm(value))
    if s is None:
        raise DataValidationError(f"Secteur inconnu : « {value} ».")
    return s


def parse_date(value: str) -> date | None:
    v = value.strip()
    if not v:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    raise DataValidationError(f"Date invalide : « {value} » (attendu AAAA-MM-JJ ou JJ/MM/AAAA).")


@dataclass(slots=True)
class ReferentialParseResult:
    securities: list[Security] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)     # « ligne N : motif »
    rows_read: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors


def read_text_safely(path: Path) -> str:
    if not path.is_file():
        raise DataImportError(f"Fichier introuvable : {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise DataImportError(f"Fichier trop volumineux ({size} octets > {MAX_FILE_BYTES}).")
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise DataImportError("Fichier binaire ou corrompu (octets nuls) : CSV attendu.")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise DataImportError("Encodage non reconnu (UTF-8 ou Windows-1252 attendu).")


def parse_referential_csv(text: str, *, status: ValidationStatus = ValidationStatus.RAW
                          ) -> ReferentialParseResult:
    res = ReferentialParseResult()
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header = next(reader)
    except StopIteration as exc:
        raise DataImportError("Fichier vide.") from exc
    cols = [_ALIASES.get(_norm(h).replace(" ", "_"), _norm(h).replace(" ", "_")) for h in header]
    missing = [c for c in REQUIRED_COLUMNS if c not in cols]
    if missing:
        raise DataImportError(f"Colonnes obligatoires absentes : {', '.join(missing)}.")
    idx = {c: i for i, c in enumerate(cols)}
    seen: dict[str, int] = {}
    seen_isin: dict[str, int] = {}
    for lineno, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        res.rows_read += 1
        if res.rows_read > MAX_ROWS:
            raise DataImportError(f"Plus de {MAX_ROWS} lignes : fichier refusé.")

        def get(col: str, row: list[str] = row) -> str:
            i = idx.get(col)
            return row[i].strip() if i is not None and i < len(row) else ""

        try:
            sym = get("symbole").upper()
            if sym in seen:
                raise DataValidationError(f"symbole {sym} en double (déjà ligne {seen[sym]}).")
            isin = get("isin").upper() or None
            if isin and isin in seen_isin:
                raise DataValidationError(f"ISIN {isin} en double (déjà ligne {seen_isin[isin]}).")
            sec = Security(symbol=sym, name=get("nom"), country=parse_country(get("pays")),
                           sector=parse_sector(get("secteur")), isin=isin,
                           listing_date=parse_date(get("date_introduction")),
                           delisting_date=parse_date(get("date_radiation")), status=status)
        except DataValidationError as exc:
            res.errors.append(f"ligne {lineno} : {exc}")
            continue
        seen[sym] = lineno
        if isin:
            seen_isin[isin] = lineno
        res.securities.append(sec)
    return res


def parse_referential_file(path: Path) -> ReferentialParseResult:
    return parse_referential_csv(read_text_safely(path))
