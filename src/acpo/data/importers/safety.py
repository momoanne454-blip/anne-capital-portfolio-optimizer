"""Contrôles de sécurité des fichiers importés (taille, type, archives Excel)."""

from __future__ import annotations

import zipfile
from pathlib import Path

from acpo.core.errors import DataImportError

MAX_CSV_BYTES = 50 * 1024 * 1024
MAX_XLSX_BYTES = 50 * 1024 * 1024
MAX_XLSX_UNCOMPRESSED = 300 * 1024 * 1024
MAX_COMPRESSION_RATIO = 200
MAX_ROWS = 2_000_000


def check_csv(path: Path) -> bytes:
    if not path.is_file():
        raise DataImportError(f"Fichier introuvable : {path}")
    size = path.stat().st_size
    if size == 0:
        raise DataImportError("Fichier vide.")
    if size > MAX_CSV_BYTES:
        raise DataImportError(f"Fichier trop volumineux ({size / 1e6:.1f} Mo).")
    raw = path.read_bytes()
    if raw[:4] == b"PK\x03\x04":
        raise DataImportError("Ce fichier est une archive (probablement Excel) : "
                              "choisissez l'import Excel.")
    if b"\x00" in raw[:65536]:
        raise DataImportError("Fichier binaire ou corrompu (octets nuls) : CSV attendu.")
    return raw


def decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise DataImportError("Encodage non reconnu (UTF-8 ou Windows-1252 attendu).")


def check_xlsx(path: Path) -> None:
    """Refuse les classeurs à macros, les « bombes zip » et les archives invalides."""
    if path.suffix.lower() not in (".xlsx",):
        raise DataImportError(f"Format non accepté : {path.suffix} (classeur .xlsx attendu ; "
                              "les fichiers .xls et .xlsm ne sont pas acceptés).")
    if not path.is_file():
        raise DataImportError(f"Fichier introuvable : {path}")
    size = path.stat().st_size
    if size > MAX_XLSX_BYTES:
        raise DataImportError(f"Classeur trop volumineux ({size / 1e6:.1f} Mo).")
    try:
        with zipfile.ZipFile(path) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
            if "[Content_Types].xml" not in names or not any(
                    n.startswith("xl/") for n in names):
                raise DataImportError("Ce fichier n'est pas un classeur Excel valide.")
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise DataImportError("Classeur contenant des macros : refusé.")
            total = sum(i.file_size for i in infos)
            packed = max(1, sum(i.compress_size for i in infos))
            if total > MAX_XLSX_UNCOMPRESSED or total / packed > MAX_COMPRESSION_RATIO:
                raise DataImportError("Archive Excel anormale (taux de compression suspect).")
            bad = zf.testzip()
            if bad is not None:
                raise DataImportError(f"Classeur corrompu (élément {bad}).")
    except zipfile.BadZipFile as exc:
        raise DataImportError("Classeur Excel illisible ou corrompu.") from exc
