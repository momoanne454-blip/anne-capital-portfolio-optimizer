"""Composants visuels réutilisables."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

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

_KEEP_CASE = re.compile(r"\bC?VAR\b")


def card_label(text: str) -> str:
    """Titre de carte en capitales, comme sur le tableau de bord ; « VaR », « CVaR » et les
    lettres grecques (κ, τ, δ…) gardent leur graphie."""
    up = "".join(c if "\u03b1" <= c <= "\u03c9" else c.upper() for c in text)
    return _KEEP_CASE.sub(lambda m: m.group(0).replace("VAR", "VaR"), up)


class KpiCard(QFrame):
    def __init__(self, label: str, value: str = "—", note: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        self._label = QLabel(card_label(label))
        self._label.setObjectName("cardLabel")
        # En capitales, les titres sont plus larges : ils passent à la ligne plutôt que
        # d'élargir la rangée de cartes au-delà de la fenêtre.
        self._label.setWordWrap(True)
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
    cards = all(isinstance(x, KpiCard) for x in widgets)
    for x in widgets:
        lay.addWidget(x, 1 if cards else 0)
    if not stretch_last and not cards:
        lay.addStretch(1)
    return w


class SortItem(QTableWidgetItem):
    """Cellule triée sur sa valeur : nombres dans l'ordre numérique (et non alphabétique
    du texte formaté « 11 190 » < « 2 850 »), cellules non numériques (« n.d. », « — »)
    regroupées après les nombres."""

    def _key(self) -> tuple[int, float, str]:
        v = self.data(Qt.ItemDataRole.UserRole)
        if isinstance(v, int | float) and not isinstance(v, bool):
            return (0, float(v), "")
        return (1, 0.0, self.text().casefold())

    def __lt__(self, other: QTableWidgetItem) -> bool:
        if isinstance(other, SortItem):
            return self._key() < other._key()
        return super().__lt__(other)


def _pct_format(v: float) -> str:
    return fmt_number(v, 2)


# Au-delà, le texte d'une cellule risque d'être tronqué : il est repris en infobulle.
_TOOLTIP_FROM = 16


class DataTable(QTableWidget):
    """Tableau en lecture seule, triable, à alignement numérique automatique.

    Les colonnes dont l'en-tête contient « % » sont affichées avec deux décimales
    (« 30,00 » à côté de « 27,47 », et non « 30 »), sauf format explicite.
    """

    def __init__(self, headers: Sequence[str], stretch_column: int | None = None,
                 formats: dict[int, Callable[[float], str]] | None = None) -> None:
        super().__init__(0, len(headers))
        self.formats = {j: _pct_format for j, h in enumerate(headers) if "%" in h}
        self.formats.update(formats or {})
        self.stretch_column = stretch_column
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
                item = SortItem()
                if isinstance(v, int | float) and not isinstance(v, bool):
                    # Valeur brute en UserRole (tri), texte formaté pour l'affichage.
                    item.setData(Qt.ItemDataRole.UserRole, v)
                    item.setText(self.formats[j](v) if j in self.formats else fmt_number(v))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                          | Qt.AlignmentFlag.AlignVCenter)
                else:
                    text = "" if v is None else str(v)
                    item.setText(text)
                    if len(text) >= _TOOLTIP_FROM:
                        item.setToolTip(text)
                    if v in ("n.d.", "—"):  # valeur numérique non disponible
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                              | Qt.AlignmentFlag.AlignVCenter)
                if colors and (i, j) in colors:
                    item.setForeground(QColor(colors[(i, j)]))
                self.setItem(i, j, item)
        self.setSortingEnabled(True)
        self._fit_stretch_column()

    def fit_height(self, maximum: int = 640) -> None:
        """Hauteur ajustée au contenu (lignes sur plusieurs lignes comprises), pour ne pas
        cacher la fin du tableau derrière un défilement interne."""
        rows = sum(self.rowHeight(i) for i in range(self.rowCount()))
        chrome = self.horizontalHeader().height() + 2 * self.frameWidth()
        if self.horizontalScrollBar().isVisible():
            chrome += self.horizontalScrollBar().height()
        self.setMinimumHeight(max(self.minimumHeight(), min(rows + chrome + 4, maximum)))

    def _fit_stretch_column(self) -> None:
        """La colonne extensible (souvent « Société ») ne doit pas être écrasée par les
        autres colonnes au point de n'afficher que « BANQUE … » ou un en-tête coupé :
        si la place manque, elle garde une largeur lisible et le tableau défile."""
        col = self.stretch_column
        if col is None or col >= self.columnCount():
            return
        header = self.horizontalHeader()
        wanted = min(max(header.sectionSizeHint(col), self.sizeHintForColumn(col)), 260)
        others = sum(header.sectionSize(j) for j in range(self.columnCount()) if j != col)
        room = self.viewport().width() - others
        if room >= wanted:
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        else:
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
            header.resizeSection(col, wanted)

    def resizeEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        super().resizeEvent(event)
        self._fit_stretch_column()


def fmt_change(v: float) -> str:
    """Variation en % avec signe et deux décimales (« +3,77 »)."""
    return f"{v:+.2f}".replace(".", ",")


def fmt_number(v: float, decimals: int | None = None) -> str:
    """Format français : espace fine pour les milliers, virgule décimale."""
    if decimals is None:
        decimals = 0 if float(v).is_integer() else 2
    s = f"{v:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")
    return s


class ChartCard(QFrame):
    """Carte contenant un titre, un graphique et une note de source."""

    def __init__(self, title: str, chart: QWidget, note: str = "") -> None:
        super().__init__()
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 10)
        lay.setSpacing(6)
        t = QLabel(title)
        t.setObjectName("chartTitle")
        lay.addWidget(t)
        lay.addWidget(chart, 1)
        self.note = QLabel(note)
        self.note.setObjectName("chartNote")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)


class TickerBar(QWidget):
    """Bandeau des indices et agrégats de séance."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("ticker")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.lay = QHBoxLayout(self)
        self.lay.setContentsMargins(18, 10, 18, 10)
        self.lay.setSpacing(22)

    def set_items(self, items: Sequence[tuple[str, str, str, str]]) -> None:
        """items : (nom, valeur, texte de variation, style « up »/« down »/« flat »/« »)."""
        while self.lay.count():
            it = self.lay.takeAt(0)
            w = it.widget() if it is not None else None
            if w is not None:
                w.deleteLater()
        for i, (name, value, change, style) in enumerate(items):
            if i:
                sep = QFrame()
                sep.setObjectName("tickSep")
                sep.setFrameShape(QFrame.Shape.VLine)
                self.lay.addWidget(sep)
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 0, 0, 0)
            bl.setSpacing(1)
            n = QLabel(name.upper())
            n.setObjectName("tickName")
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            v = QLabel(value)
            v.setObjectName("tickValue")
            rl.addWidget(v)
            if change:
                c = QLabel(change)
                c.setObjectName({"up": "tickUp", "down": "tickDown"}.get(style, "tickFlat"))
                rl.addWidget(c)
            rl.addStretch(1)
            bl.addWidget(n)
            bl.addWidget(row)
            self.lay.addWidget(box)
        self.lay.addStretch(1)
