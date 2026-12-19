"""Contexte applicatif partagé par l'interface : chemins, paramètres, base ouverte."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date

from acpo.core.config import Settings, SettingsStore
from acpo.core.enums import DataMode
from acpo.core.paths import AppPaths
from acpo.persistence.db import Database

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    paths: AppPaths
    store: SettingsStore
    settings: Settings
    db: Database
    today: date = field(default_factory=date.today)
    # Dernière allocation calculée (optimisation), reprise par les vues de risque.
    last_weights: dict[str, float] | None = None
    last_weights_label: str = ""

    @property
    def is_demo(self) -> bool:
        return self.db.mode is DataMode.DEMO  # mode effectif de la base ouverte

    @property
    def db_path(self) -> str:
        return str(self.db.path) if self.db.path else ":memory:"

    def open_worker_db(self) -> Database:
        """Nouvelle connexion pour un thread de travail (SQLite n'est pas partageable)."""
        assert self.db.path is not None
        return Database.open(self.db.path, self.db.mode, create=False)

    def save_settings(self, settings: Settings) -> None:
        self.store.save(settings)
        self.settings = settings

    @classmethod
    def create(cls, paths: AppPaths | None = None) -> AppContext:
        p = (paths or AppPaths.default()).ensure()
        store = SettingsStore(p.settings_file)
        settings = store.load()
        db_file = p.demo_database if settings.data_mode is DataMode.DEMO else p.database
        db = Database.open(db_file, settings.data_mode)
        log.info("Base ouverte : %s (mode %s)", db_file, settings.data_mode.value)
        return cls(p, store, settings, db)

    def close(self) -> None:
        self.db.close()
