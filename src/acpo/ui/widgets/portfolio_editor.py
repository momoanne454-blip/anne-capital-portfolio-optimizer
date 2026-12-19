"""Saisie des pondérations d'un portefeuille (partagée par les vues de risque et Monte Carlo)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from acpo.persistence.repositories import SecurityRepository
from acpo.services.analytics_service import symbols_with_prices
from acpo.services.app_context import AppContext
from acpo.ui.widgets.common import hrow


def _parse(text: str) -> float | None:
    t = text.strip().replace("\u202f", "").replace(" ", "").replace("%", "").replace(",", ".")
    if not t:
        return 0.0
    try:
        return float(t)
    except ValueError:
        return None


def _fmt(v: float) -> str:
    return "" if abs(v) < 1e-12 else f"{v:.2f}".replace(".", ",")


class PortfolioEditor(QFrame):
    """Tableau « titre / pondération (%) » avec reprise de la dernière optimisation."""

    def __init__(self, ctx: AppContext, on_change: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.ctx = ctx
        self.on_change = on_change
        self.setObjectName("card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        self.source = QLabel("Portefeuille saisi manuellement.")
        self.source.setObjectName("muted")
        self.source.setWordWrap(True)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Symbole", "Société", "Poids (%)"])
        self.table.verticalHeader().setVisible(False)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setMinimumHeight(240)
        self.table.itemChanged.connect(self._changed)
        self.sum_label = QLabel()
        self.last_btn = QPushButton("Reprendre la dernière optimisation")
        self.last_btn.clicked.connect(self.load_last)
        eq = QPushButton("Équipondéré (titres saisis)")
        eq.clicked.connect(self.equal_weight)
        norm = QPushButton("Normaliser à 100 %")
        norm.clicked.connect(self.normalize)
        clear = QPushButton("Tout effacer")
        clear.clicked.connect(self.clear)
        lay.addWidget(self.source)
        lay.addWidget(self.table)
        lay.addWidget(hrow(self.last_btn, eq, norm, clear, self.sum_label))
        self._loading = False

    # ------------------------------------------------------------------ données

    def refresh(self) -> None:
        current = self.raw_weights()
        avail = symbols_with_prices(self.ctx.db)
        min_obs = self.ctx.settings.data_quality.min_observations
        syms = [s for s, n in avail if n >= min_obs]
        names = {x.symbol: x.name for x in SecurityRepository(self.ctx.db).find()}
        self._loading = True
        self.table.setRowCount(len(syms))
        for r, s in enumerate(syms):
            a = QTableWidgetItem(s)
            a.setFlags(a.flags() & ~Qt.ItemFlag.ItemIsEditable)
            b = QTableWidgetItem(names.get(s, s))
            b.setFlags(b.flags() & ~Qt.ItemFlag.ItemIsEditable)
            c = QTableWidgetItem(_fmt(current.get(s, 0.0) * 100))
            c.setData(Qt.ItemDataRole.UserRole, float(current.get(s, 0.0)))
            c.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(r, 0, a)
            self.table.setItem(r, 1, b)
            self.table.setItem(r, 2, c)
        self._loading = False
        self.last_btn.setEnabled(bool(self.ctx.last_weights))
        self._update_sum()

    def symbols(self) -> list[str]:
        return [it.text() for r in range(self.table.rowCount())
                if (it := self.table.item(r, 0)) is not None]

    def raw_weights(self) -> dict[str, float]:
        """Pondérations saisies (fractions), non normalisées ; lève si une cellule est invalide."""
        out: dict[str, float] = {}
        for r in range(self.table.rowCount()):
            s, v = self.table.item(r, 0), self.table.item(r, 2)
            if s is None or v is None:
                continue
            exact = v.data(Qt.ItemDataRole.UserRole)
            if isinstance(exact, float) and v.text() == _fmt(exact * 100):
                if abs(exact) > 1e-12:          # valeur reprise telle quelle (non arrondie)
                    out[s.text()] = exact
                continue
            x = _parse(v.text())
            if x is None:
                raise ValueError(f"Pondération illisible pour {s.text()} : « {v.text()} ».")
            if abs(x) > 1e-12:
                out[s.text()] = x / 100
        return out

    def set_weights(self, weights: dict[str, float], source: str) -> None:
        self._loading = True
        for r in range(self.table.rowCount()):
            s, v = self.table.item(r, 0), self.table.item(r, 2)
            if s is not None and v is not None:
                x = float(weights.get(s.text(), 0.0))
                v.setText(_fmt(x * 100))
                v.setData(Qt.ItemDataRole.UserRole, x)
        self._loading = False
        missing = [k for k in weights if k not in self.symbols()]
        self.source.setText(source + (f" Titres sans historique suffisant ignorés : "
                                      f"{', '.join(missing)}." if missing else ""))
        self._update_sum()
        self._notify()

    # ------------------------------------------------------------------ actions

    def load_last(self) -> None:
        if self.ctx.last_weights:
            self.set_weights(dict(self.ctx.last_weights),
                             f"Portefeuille repris de l'optimisation : "
                             f"{self.ctx.last_weights_label}.")

    def equal_weight(self) -> None:
        try:
            w = self.raw_weights()
        except ValueError:
            w = {}
        syms = list(w) or self.symbols()
        if syms:
            self.set_weights({s: 1 / len(syms) for s in syms},
                             f"Portefeuille équipondéré sur {len(syms)} titre(s).")

    def normalize(self) -> None:
        try:
            w = self.raw_weights()
        except ValueError:
            return
        tot = sum(w.values())
        if abs(tot) > 1e-12:
            self.set_weights({k: v / tot for k, v in w.items()},
                             "Pondérations normalisées pour totaliser 100 %.")

    def clear(self) -> None:
        self.set_weights({}, "Portefeuille saisi manuellement.")

    # ------------------------------------------------------------------ interne

    def _changed(self, _item: QTableWidgetItem) -> None:
        if not self._loading:
            self.source.setText("Portefeuille saisi manuellement.")
            self._update_sum()
            self._notify()

    def _notify(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def _update_sum(self) -> None:
        try:
            tot = sum(self.raw_weights().values())
        except ValueError as exc:
            self.sum_label.setText(str(exc))
            self.sum_label.setStyleSheet("color: #EF4444;")
            return
        ok = abs(tot - 1) <= 1e-4
        self.sum_label.setText(f"Somme : {tot * 100:.2f} %".replace(".", ","))
        self.sum_label.setStyleSheet(f"color: {'#22C55E' if ok else '#F5B700'}; "
                                     "font-weight: bold;")
