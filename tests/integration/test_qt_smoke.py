"""Vérifie que la pile Qt (dont WebEngine, requis pour Plotly) se charge hors écran."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.gui


def test_qt_widgets_and_webengine_available(qtbot) -> None:  # type: ignore[no-untyped-def]
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QLabel

    label = QLabel("ANNE CAPITAL ADVISORY")
    qtbot.addWidget(label)
    assert label.text() == "ANNE CAPITAL ADVISORY"
    assert QWebEngineView is not None
