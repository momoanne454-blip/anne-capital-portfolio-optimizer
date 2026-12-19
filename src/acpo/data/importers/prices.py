"""Lecture de fichiers d'historiques de cours (CSV ou Excel).

Deux dispositions acceptées :

* **longue** (recommandée) : une ligne par titre et par séance ::

      symbole ; date ; cloture ; ouverture ; plus_haut ; plus_bas ; volume ; valeur

  Seules ``symbole``, ``date`` et ``cloture`` sont obligatoires.

* **large** : une colonne ``date`` puis une colonne de cours de clôture par symbole.

La lecture ne fait que structurer le fichier : la validation métier est faite
par :mod:`acpo.data.validation`.
"""

from __future__ import annotations

import csv
import io
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from acpo.core.errors import DataImportError
from acpo.data.importers.safety import MAX_ROWS, check_csv, check_xlsx, decode_text

LONG_COLUMNS = ("symbole", "date", "cloture", "ouverture", "plus_haut", "plus_bas",
                "volume", "valeur")
_ALIASES = {
    "symbol": "symbole", "ticker": "symbole", "code": "symbole", "titre": "symbole",
    "seance": "date", "date_seance": "date",
    "close": "cloture", "cours": "cloture", "cours_cloture": "cloture",
    "cours_de_cloture": "cloture", "dernier_cours": "cloture",
    "open": "ouverture", "cours_ouverture": "ouverture",
    "high": "plus_haut", "haut": "plus_haut", "low": "plus_bas", "bas": "plus_bas",
    "volume_echange": "volume", "quantite": "volume", "titres_echanges": "volume",
    "valeur_echangee": "valeur", "valeur_transactions": "valeur", "value": "valeur",
    "montant": "valeur",
}


def normalize_header(h: object) -> str:
    t = unicodedata.normalize("NFKD", str(h or "")).encode("ascii", "ignore").decode()
    t = "_".join(t.lower().replace("(fcfa)", "").replace("-", " ").replace("'", " ").split())
    return _ALIASES.get(t, t)


@dataclass(frozen=True, slots=True)
class RawPriceRow:
    """Ligne brute non validée ; ``line`` = numéro de ligne dans le fichier source."""

    line: int
    symbol: str
    date: Any
    close: Any
    open: Any = None
    high: Any = None
    low: Any = None
    volume: Any = None
    value: Any = None


@dataclass(slots=True)
class ParsedPriceFile:
    layout: str                      # « longue » ou « large »
    rows: list[RawPriceRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _from_table(header: list[object], body: Iterable[tuple[int, list[Any]]]) -> ParsedPriceFile:
    cols = [normalize_header(h) for h in header]
    if "date" not in cols:
        raise DataImportError("Colonne « date » introuvable dans l'en-tête.")
    if len(set(c for c in cols if c)) != len([c for c in cols if c]):
        raise DataImportError(f"En-tête avec colonnes en double : {cols}")
    idx = {c: i for i, c in enumerate(cols) if c}

    def cell(row: list[Any], name: str) -> Any:
        i = idx.get(name)
        if i is None or i >= len(row):
            return None
        v = row[i]
        return v.strip() if isinstance(v, str) else v

    count = 0
    if "symbole" in idx:
        if "cloture" not in idx:
            raise DataImportError("Colonne « cloture » introuvable (disposition longue).")
        res = ParsedPriceFile("longue")
        for line, row in body:
            if all(v in (None, "") for v in row):
                continue
            count += 1
            if count > MAX_ROWS:
                raise DataImportError(f"Plus de {MAX_ROWS} lignes : fichier refusé.")
            sym = str(cell(row, "symbole") or "").strip().upper()
            res.rows.append(RawPriceRow(line, sym, cell(row, "date"), cell(row, "cloture"),
                                        cell(row, "ouverture"), cell(row, "plus_haut"),
                                        cell(row, "plus_bas"), cell(row, "volume"),
                                        cell(row, "valeur")))
        return res

    # Disposition large : date + une colonne par symbole.
    symbols = [(i, str(h).strip().upper()) for i, h in enumerate(header)
               if i != idx["date"] and str(h or "").strip()]
    if not symbols:
        raise DataImportError("Aucune colonne de titre trouvée (disposition large).")
    res = ParsedPriceFile("large")
    for line, row in body:
        if all(v in (None, "") for v in row):
            continue
        d = row[idx["date"]] if idx["date"] < len(row) else None
        for i, sym in symbols:
            v = row[i] if i < len(row) else None
            if v in (None, ""):
                continue                    # absence de cotation : pas de ligne
            count += 1
            if count > MAX_ROWS:
                raise DataImportError(f"Plus de {MAX_ROWS} valeurs : fichier refusé.")
            res.rows.append(RawPriceRow(line, sym, d, v.strip() if isinstance(v, str) else v))
    return res


def parse_price_csv_text(text: str) -> ParsedPriceFile:
    sample = text[:8192]
    delimiter = ";" if sample.count(";") >= max(sample.count(","), sample.count("\t")) else (
        "\t" if sample.count("\t") > sample.count(",") else ",")
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        header: list[object] = list(next(reader))
    except StopIteration as exc:
        raise DataImportError("Fichier vide.") from exc
    return _from_table(header, ((n, list(r)) for n, r in enumerate(reader, start=2)))


def parse_price_csv(path: Path) -> ParsedPriceFile:
    return parse_price_csv_text(decode_text(check_csv(path)))


def list_sheets(path: Path) -> list[str]:
    from openpyxl import load_workbook

    check_xlsx(path)
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def parse_price_xlsx(path: Path, sheet: str | None = None) -> ParsedPriceFile:
    from openpyxl import load_workbook

    check_xlsx(path)
    try:
        wb = load_workbook(path, read_only=True, data_only=True)
    except Exception as exc:
        raise DataImportError(f"Classeur Excel illisible : {exc}") from exc
    try:
        if sheet is not None and sheet not in wb.sheetnames:
            raise DataImportError(f"Feuille « {sheet} » introuvable ({', '.join(wb.sheetnames)}).")
        ws = wb[sheet] if sheet else wb.worksheets[0]
        it = ws.iter_rows(values_only=True)
        try:
            header = list(next(it))
        except StopIteration as exc:
            raise DataImportError("Feuille vide.") from exc
        return _from_table(header, ((n, list(r)) for n, r in enumerate(it, start=2)))
    finally:
        wb.close()


def parse_price_file(path: Path, sheet: str | None = None) -> ParsedPriceFile:
    ext = path.suffix.lower()
    if ext in (".csv", ".txt", ".tsv"):
        return parse_price_csv(path)
    if ext in (".xlsx", ".xlsm", ".xls"):
        return parse_price_xlsx(path, sheet)
    raise DataImportError(f"Type de fichier non pris en charge : {ext or '(aucune extension)'}")


def write_price_template(path: Path) -> Path:
    """Écrit un modèle d'import vide (en-tête seule), en CSV ou en Excel."""
    header = ["symbole", "date", "cloture", "ouverture", "plus_haut", "plus_bas",
              "volume", "valeur"]
    if path.suffix.lower() == ".xlsx":
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "cours"
        ws.append(header)
        notes = wb.create_sheet("notice")
        for line in (
            ["Modèle d'import ACPO — historiques de cours BRVM (FCFA)"],
            ["symbole : symbole BRVM ; date : AAAA-MM-JJ ou JJ/MM/AAAA"],
            ["cloture obligatoire ; ouverture, plus_haut, plus_bas, volume, valeur facultatifs"],
            ["volume = nombre de titres échangés ; valeur = montant échangé en FCFA"],
            ["N'inscrivez que des données réelles, avec leur source déclarée à l'import."],
        ):
            notes.append(line)
        wb.save(path)
    else:
        path.write_text(";".join(header) + "\n", encoding="utf-8")
    return path
