"""Sauvegarde et restauration de la base (API de sauvegarde en ligne de SQLite)."""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from acpo.core.enums import DataMode
from acpo.core.errors import PersistenceError
from acpo.persistence.db import SCHEMA_VERSION, Database

log = logging.getLogger(__name__)
_PREFIX = "acpo-sauvegarde-"


def _check_file(path: Path) -> tuple[int, str | None]:
    """Contrôle d'intégrité d'un fichier de base ; renvoie (version de schéma, mode)."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise PersistenceError(f"Fichier de base illisible : {path} ({exc})") from exc
    try:
        res = [r[0] for r in conn.execute("PRAGMA integrity_check")]
        if res != ["ok"]:
            raise PersistenceError(f"Sauvegarde corrompue : {path} — {'; '.join(res[:5])}")
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        try:
            row = conn.execute("SELECT value FROM app_meta WHERE key='data_mode'").fetchone()
        except sqlite3.Error:
            row = None
        return version, None if row is None else str(row[0])
    except sqlite3.DatabaseError as exc:
        raise PersistenceError(f"Le fichier n'est pas une base ACPO valide : {path}") from exc
    finally:
        conn.close()


def backup(db: Database, dest_dir: Path, *, keep: int | None = 30) -> Path:
    """Copie cohérente de la base dans ``dest_dir`` (vérifiée), avec rotation."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    tag = "DEMO-" if db.mode is DataMode.DEMO else ""
    target = dest_dir / f"{_PREFIX}{tag}{stamp}.sqlite"
    dst = sqlite3.connect(str(target))
    try:
        db.conn.backup(dst)
    finally:
        dst.close()
    _check_file(target)
    log.info("Sauvegarde créée : %s", target)
    if keep is not None:
        olds = sorted(dest_dir.glob(f"{_PREFIX}{tag}*.sqlite"))
        if tag == "":
            olds = [p for p in olds if "DEMO-" not in p.name]
        for old in olds[:-keep] if keep > 0 else []:
            old.unlink(missing_ok=True)
    return target


def auto_backup(db: Database, dest_dir: Path, *, min_interval_hours: float = 24.0,
                keep: int = 30) -> Path | None:
    """Sauvegarde automatique (au démarrage) si la dernière sauvegarde du même mode date de
    plus de ``min_interval_hours``. Renvoie le fichier créé, ou ``None``."""
    tag = "DEMO-" if db.mode is DataMode.DEMO else ""
    same = [p for p in dest_dir.glob(f"{_PREFIX}{tag}*.sqlite")
            if tag or "DEMO-" not in p.name] if dest_dir.exists() else []
    if same:
        newest = max(p.stat().st_mtime for p in same)
        if (datetime.now().timestamp() - newest) < min_interval_hours * 3600:
            return None
    return backup(db, dest_dir, keep=keep)


def list_backups(dest_dir: Path) -> list[Path]:
    return sorted(dest_dir.glob(f"{_PREFIX}*.sqlite"), reverse=True)


def restore(source: Path, db: Database, safety_dir: Path) -> Path:
    """Restaure ``source`` dans la base ouverte ``db``.

    Vérifie l'intégrité, la version du schéma et le mode (production/démo) du
    fichier, puis sauvegarde l'état actuel avant de l'écraser. Renvoie le
    chemin de cette sauvegarde de sécurité.
    """
    version, mode = _check_file(source)
    if version > SCHEMA_VERSION:
        raise PersistenceError(
            f"Sauvegarde au schéma v{version}, plus récent que ce logiciel (v{SCHEMA_VERSION}).")
    if mode != db.mode.value:
        raise PersistenceError(
            f"Sauvegarde en mode « {mode} » incompatible avec la base « {db.mode.value} ».")
    safety = backup(db, safety_dir, keep=None)
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        src.backup(db.conn)
    finally:
        src.close()
    db._migrate()   # une sauvegarde plus ancienne est mise au schéma courant
    problems = db.integrity_check()
    if problems:
        raise PersistenceError("Base restaurée incohérente : " + "; ".join(problems[:5]))
    log.info("Base restaurée depuis %s (sauvegarde de sécurité : %s)", source, safety)
    return safety
