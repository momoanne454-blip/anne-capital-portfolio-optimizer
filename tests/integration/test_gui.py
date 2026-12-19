"""L'interface démarre, chaque page s'affiche et se rafraîchit sans erreur (hors écran)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from acpo.core.paths import AppPaths
from acpo.services.app_context import AppContext
from acpo.services.market_data_service import sync_brvm
from tests.unit.test_brvm_connector import recorded_fetch

pytestmark = pytest.mark.gui


def test_all_pages_render_with_real_snapshot(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.ui import theme
    from acpo.ui.main_window import NAV, MainWindow
    from acpo.ui.views.placeholder import PlannedView

    ctx = AppContext.create(AppPaths(tmp_path / "home"))
    ctx.today = date(2026, 12, 19)
    sync_brvm(ctx.db, settings=ctx.settings, today=ctx.today, fetch=recorded_fetch)
    from PySide6.QtWidgets import QApplication

    theme.apply(QApplication.instance())  # type: ignore[arg-type]
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    for i, name in enumerate(NAV):
        win.nav.setCurrentRow(i)
        assert win.page_title.text() == name
    universe = win.views[1]
    assert universe.table.rowCount() == 48  # type: ignore[attr-defined]
    win.nav.setCurrentRow(0)
    dashboard = win.views[0]
    assert dashboard.k_data._value.text() == "48"  # type: ignore[attr-defined]
    assert "Mds FCFA" in dashboard.k_cap._value.text()  # type: ignore[attr-defined]
    assert dashboard.k_breadth._value.text() == "13 · 25 · 10"  # type: ignore[attr-defined]
    planned = [v for v in win.views if isinstance(v, PlannedView)]
    assert len(planned) == 4 and all("Phase" in v.subtitle for v in planned)
    ctx.close()
