"""Lancement de l'interface graphique."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from acpo.core.logging_setup import install_excepthook, setup_logging
from acpo.core.paths import AppPaths
from acpo.services.app_context import AppContext
from acpo.ui import theme
from acpo.ui.main_window import MainWindow


def run() -> int:
    paths = AppPaths.default().ensure()
    logger = setup_logging(paths.logs, console=False)
    install_excepthook(logger)
    app = QApplication.instance() or QApplication(sys.argv)
    assert isinstance(app, QApplication)
    app.setApplicationName("ACPO")
    app.setOrganizationName("ANNE CAPITAL ADVISORY")
    theme.apply(app)
    try:
        ctx = AppContext.create(paths)
    except Exception as exc:
        QMessageBox.critical(None, "ACPO — démarrage impossible", str(exc))
        return 1
    win = MainWindow(ctx)
    win.show()
    code = app.exec()
    ctx.close()
    return int(code)
