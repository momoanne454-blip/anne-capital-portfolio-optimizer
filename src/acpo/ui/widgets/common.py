"""Composants visuels réutilisables."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class KpiCard(QFrame):
    def __init__(self, label: str, value: str = "—", note: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        self._label = QLabel(label)
        self._label.setObjectName("cardLabel")
        self._value = QLabel(value)
        self._value.setObjectName("cardValue")
        self._note = QLabel(note)
        self._note.setObjectName("cardNote")
        self._note.setWordWrap(True)
        for w in (self._label, self._value, self._note):
            lay.addWidget(w)

    def set(self, value: str, note: str | None = None, color: str | None = None) -> None:
        self._value.setText(value)
        self._value.setStyleSheet(f"color: {color};" if color else "")
        if note is not None:
            self._note.setText(note)


def notice(text: str, kind: str = "notice") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(kind)
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.TextFormat.RichText)
    return lbl


def section(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("sectionTitle")
    return lbl


def hrow(*widgets: QWidget, stretch_last: bool = False) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(12)
    for x in widgets:
        lay.addWidget(x)
    if not stretch_last:
        lay.addStretch(1)
    return w


class DataTable(QTableWidget):
    """Tableau en lecture seule, triable, à alignement numérique automatique."""

    def __init__(self, headers: Sequence[str], stretch_column: int | None = None) -> None:
        super().__init__(0, len(headers))
        self.setHorizontalHeaderLabels(list(headers))
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.setShowGrid(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.horizontalHeader().setStretchLastSection(stretch_column is None)
        if stretch_column is not None:
            self.horizontalHeader().setSectionResizeMode(stretch_column,
                                                         QHeaderView.ResizeMode.Stretch)
        # Pas de tri initial : l'ordre fourni est conservé jusqu'au clic sur un en-tête.
        self.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.setSortingEnabled(True)

    def fill(self, rows: Sequence[Sequence[object]],
             colors: dict[tuple[int, int], str] | None = None) -> None:
        self.setSortingEnabled(False)
        self.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, v in enumerate(row):
                item = QTableWidgetItem()
                if isinstance(v, int | float) and not isinstance(v, bool):
                    item.setData(Qt.ItemDataRole.DisplayRole, v)
                    item.setText(fmt_number(v))
                    item.setData(Qt.ItemDataRole.UserRole, v)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                else:
                    item.setText("" if v is None else str(v))
                if colors and (i, j) in colors:
                    item.setForeground(QColor(colors[(i, j)]))
                self.setItem(i, j, item)
        self.setSortingEnabled(True)


def fmt_number(v: float, decimals: int | None = None) -> str:
    """Format français : espace fine pour les milliers, virgule décimale."""
    if decimals is None:
        decimals = 0 if float(v).is_integer() else 2
    s = f"{v:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")
    return s
