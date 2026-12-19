"""Emplacements des fichiers de l'application (données, journaux, sauvegardes)."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

ENV_HOME = "ACPO_HOME"


def default_home() -> Path:
    """Répertoire racine des données utilisateur.

    Ordre : variable ``ACPO_HOME`` ; Windows ``%APPDATA%\\AnneCapital\\ACPO`` ;
    macOS ``~/Library/Application Support/AnneCapital/ACPO`` ;
    autres : ``$XDG_DATA_HOME/annecapital/acpo``.
    """
    override = os.environ.get(ENV_HOME)
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        return base / "AnneCapital" / "ACPO"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AnneCapital" / "ACPO"
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "annecapital" / "acpo"


@dataclass(frozen=True, slots=True)
class AppPaths:
    home: Path

    @property
    def data(self) -> Path:
        return self.home / "data"

    @property
    def database(self) -> Path:
        return self.data / "acpo.sqlite"

    @property
    def demo_database(self) -> Path:
        """Base de démonstration, physiquement séparée de la base de production."""
        return self.data / "acpo_DEMO.sqlite"

    @property
    def logs(self) -> Path:
        return self.home / "logs"

    @property
    def backups(self) -> Path:
        return self.home / "backups"

    @property
    def reports(self) -> Path:
        return self.home / "reports"

    @property
    def settings_file(self) -> Path:
        return self.home / "settings.json"

    def ensure(self) -> AppPaths:
        for p in (self.data, self.logs, self.backups, self.reports):
            p.mkdir(parents=True, exist_ok=True)
        return self

    @classmethod
    def default(cls) -> AppPaths:
        return cls(default_home())
