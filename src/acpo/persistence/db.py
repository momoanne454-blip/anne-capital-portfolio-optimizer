"""Connexion SQLite, migrations et garde-fou production / démonstration."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path

from acpo import __version__
from acpo.core.enums import Country, DataMode, Sector
from acpo.core.errors import PersistenceError

log = logging.getLogger(__name__)

SECTOR_CLASSIFICATION = "BRVM 2023"

# Chaque migration fait passer PRAGMA user_version de i à i+1.
MIGRATIONS: tuple[str, ...] = ("schema_v1.sql", "schema_v2.sql", "schema_v3.sql")
SCHEMA_VERSION = len(MIGRATIONS)


def _read_sql(name: str) -> str:
    return resources.files("acpo.persistence").joinpath(name).read_text(encoding="utf-8")


class Database:
    """Base ACPO. Utiliser :meth:`open` plutôt que le constructeur."""

    def __init__(self, conn: sqlite3.Connection, path: Path | None, mode: DataMode) -> None:
        self.conn = conn
        self.path = path
        self.mode = mode

    # ------------------------------------------------------------------ ouverture
    @classmethod
    def open(cls, path: Path | str, mode: DataMode = DataMode.PRODUCTION, *,
             create: bool = True) -> Database:
        """Ouvre (et crée ou migre si besoin) la base.

        Refuse d'ouvrir une base de démonstration en mode production et
        inversement, pour qu'aucune donnée fictive ne contamine la production.
        """
        in_memory = str(path) == ":memory:"
        p = None if in_memory else Path(path)
        if p is not None:
            if not p.exists() and not create:
                raise PersistenceError(f"Base introuvable : {p}")
            p.parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(":memory:" if p is None else str(p),
                                   detect_types=0, isolation_level=None)
        except sqlite3.Error as exc:
            raise PersistenceError(f"Impossible d'ouvrir la base {path} : {exc}") from exc
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA trusted_schema = OFF")   # défense en profondeur
        if p is not None:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
        db = cls(conn, p, mode)
        try:
            db._migrate()
            db._check_mode()
        except BaseException:
            conn.close()
            raise
        return db

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ transactions
    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Transaction explicite : tout ou rien."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    # ------------------------------------------------------------------ métadonnées
    @property
    def schema_version(self) -> int:
        return int(self.conn.execute("PRAGMA user_version").fetchone()[0])

    def meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row[0])

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute("INSERT INTO app_meta(key, value) VALUES (?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def integrity_check(self) -> list[str]:
        """Liste des problèmes d'intégrité (vide si la base est saine)."""
        problems = [str(r[0]) for r in self.conn.execute("PRAGMA integrity_check")]
        problems = [] if problems == ["ok"] else problems
        fk = self.conn.execute("PRAGMA foreign_key_check").fetchall()
        problems += [f"Clé étrangère invalide : table {r[0]}, ligne {r[1]} → {r[2]}" for r in fk]
        return problems

    # ------------------------------------------------------------------ interne
    def _migrate(self) -> None:
        current = self.schema_version
        if current > SCHEMA_VERSION:
            raise PersistenceError(
                f"La base est au schéma v{current}, plus récent que celui de ce logiciel "
                f"(v{SCHEMA_VERSION}). Mettez ACPO à jour.")
        for version in range(current, SCHEMA_VERSION):
            script = _read_sql(MIGRATIONS[version])
            log.info("Migration du schéma v%d → v%d", version, version + 1)
            try:
                self.conn.executescript(
                    "BEGIN;\n" + script + f"\nPRAGMA user_version = {version + 1};\nCOMMIT;")
            except sqlite3.Error as exc:
                if self.conn.in_transaction:
                    self.conn.execute("ROLLBACK")
                raise PersistenceError(f"Échec de la migration v{version + 1} : {exc}") from exc
            if version == 0:
                self._seed_reference_tables()

    def _seed_reference_tables(self) -> None:
        with self.transaction() as c:
            c.executemany("INSERT INTO country(code, label) VALUES (?, ?)",
                          [(x.value, x.label) for x in Country])
            c.executemany("INSERT INTO sector(code, label, classification) VALUES (?, ?, ?)",
                          [(s.value, s.label, SECTOR_CLASSIFICATION) for s in Sector])
            c.executemany("INSERT INTO market_index(code, name, notes) VALUES (?, ?, ?)", [
                ("BRVM-C", "BRVM Composite", "Indice de l'ensemble des actions cotées."),
                ("BRVM-30", "BRVM 30", "Indice des 30 valeurs les plus liquides "
                 "(remplace le BRVM 10) ; historique plus court — couverture à vérifier."),
                ("BRVM-PRES", "BRVM Prestige", "Indice des valeurs du compartiment Prestige."),
            ])
            c.execute("INSERT INTO app_meta(key, value) VALUES ('data_mode', ?)",
                      (self.mode.value,))
            c.execute("INSERT INTO app_meta(key, value) VALUES ('created_with', ?)",
                      (__version__,))

    def _check_mode(self) -> None:
        stored = self.meta("data_mode")
        if stored != self.mode.value:
            raise PersistenceError(
                f"Base en mode « {stored} » ouverte en mode « {self.mode.value} » : refusé "
                "pour éviter tout mélange entre données de démonstration et de production.")
