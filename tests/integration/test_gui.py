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
    assert type(win.views[11]).__name__ == "ReportsView"
    ctx.close()


def test_reports_view_generates_files_and_self_test_runs(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from dataclasses import replace

    from acpo.core.config import SettingsStore
    from acpo.core.enums import DataMode
    from acpo.services.demo_data import generate_demo_data
    from acpo.ui.main_window import MainWindow

    paths = AppPaths(tmp_path / "home").ensure()
    store = SettingsStore(paths.settings_file)
    store.save(replace(store.load(), data_mode=DataMode.DEMO))
    ctx = AppContext.create(paths)
    ctx.today = date(2026, 12, 18)
    generate_demo_data(ctx.db, end=ctx.today)
    ctx.last_weights = {"DMBNK": 0.5, "DMTEL": 0.5}
    ctx.last_weights_label = "Test"
    win = MainWindow(ctx)
    qtbot.addWidget(win)
    rep = win.views[11]
    win.nav.setCurrentRow(11)
    rep.out_dir.setText(str(tmp_path / "out"))  # type: ignore[attr-defined]
    rep.with_frontier.setChecked(False)  # type: ignore[attr-defined]
    rep.generate(pdf=True, xlsx=True)  # type: ignore[attr-defined]
    qtbot.waitUntil(lambda: rep.files.count() == 2, timeout=60_000)  # type: ignore[attr-defined]
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert len(names) == 2 and all(n.endswith(("_DEMO.pdf", "_DEMO.xlsx")) for n in names)
    assert rep.last is not None and rep.k_vol._value.text() != "—"  # type: ignore[attr-defined]

    settings_view = win.views[12]
    settings_view.self_test()  # type: ignore[attr-defined]
    qtbot.waitUntil(lambda: "contrôles réussis" in settings_view.selftest_out.text(),  # type: ignore[attr-defined]
                    timeout=120_000)
    assert "9/9" in settings_view.selftest_out.text()  # type: ignore[attr-defined]
    ctx.close()


def test_settings_costs_seed_backup_and_guide(qtbot, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMessageBox

    from acpo.ui.views.settings_view import SettingsView

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    opened: list[str] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url.toLocalFile()))
    ctx = AppContext.create(AppPaths(tmp_path / "home"))
    v = SettingsView(ctx)
    qtbot.addWidget(v)
    v.refresh()
    v.cost_set.setChecked(True)
    v.c_brok.setValue(0.6)
    v.c_tax.setValue(18.0)
    v.c_source.setText("Grille SGI (test)")
    v.seed_spin.setValue(123)
    v.save()
    c = ctx.settings.costs
    assert c.brokerage_rate == pytest.approx(0.006) and c.tax_rate == pytest.approx(0.18)
    assert ctx.settings.random_seed == 123
    v.backup_now()
    assert v.backups.count() == 1
    v.backups.setCurrentRow(0)
    v.restore_selected()
    assert v.backups.count() == 2          # sauvegarde de sécurité avant restauration
    pdf = v.open_guide()
    assert pdf is not None and pdf.read_bytes()[:5] == b"%PDF-" and opened
    ctx.close()
