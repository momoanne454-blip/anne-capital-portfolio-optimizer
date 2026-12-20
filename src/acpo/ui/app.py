"""Lancement de l'interface graphique."""

from __future__ import annotations

import sys
from importlib import resources
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from acpo import __version__
from acpo.core.logging_setup import install_excepthook, setup_logging
from acpo.core.paths import AppPaths
from acpo.persistence.backup import auto_backup
from acpo.services.app_context import AppContext
from acpo.ui import theme
from acpo.ui.main_window import MainWindow


def resource_path(*parts: str) -> Path | None:
    """Chemin d'une ressource empaquetée (fonctionne aussi dans l'exécutable PyInstaller)."""
    p = Path(str(resources.files("acpo.resources").joinpath(*parts)))
    return p if p.is_file() else None


def app_icon() -> QIcon:
    p = resource_path("branding", "acpo.ico") or resource_path("branding", "acpo.png")
    return QIcon(str(p)) if p else QIcon()


def _windows_app_id() -> None:
    """Identifiant d'application Windows : la barre des tâches affiche l'icône d'ACPO
    (et non celle de Python) et regroupe correctement les fenêtres."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(  # type: ignore[attr-defined,unused-ignore]
            "AnneCapitalAdvisory.ACPO")


def run() -> int:
    paths = AppPaths.default().ensure()
    logger = setup_logging(paths.logs, console=False)
    install_excepthook(logger)
    _windows_app_id()
    app = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("ACPO")
    app.setOrganizationName("ANNE CAPITAL ADVISORY")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    theme.apply(app)
    try:
        ctx = AppContext.create(paths)
    except Exception as exc:
        QMessageBox.critical(None, "ACPO — démarrage impossible", str(exc))
        return 1
    try:
        auto_backup(ctx.db, paths.backups)
    except Exception:  # une sauvegarde impossible ne doit pas empêcher le travail
        logger.exception("Sauvegarde automatique impossible")
    win = MainWindow(ctx)
    win.show()
    code = app.exec()
    ctx.close()
    return int(code)
