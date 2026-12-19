from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
)

from acpo.core.enums import Country, Sector
from acpo.persistence.repositories import PriceRepository, SecurityRepository, SnapshotRepository
from acpo.services.app_context import AppContext
from acpo.services.market_data_service import BrvmSyncReport, sync_brvm
from acpo.services.referential_service import load_referential
from acpo.ui import theme
from acpo.ui.views.base import View
from acpo.ui.widgets.common import DataTable, fmt_change, hrow, notice
from acpo.ui.workers import run_task

HEADERS = ["Symbole", "Société", "Secteur", "Pays", "Dernier cours (FCFA)", "Var. (%)",
           "Date", "Volume", "Données", "Référentiel"]


class UniverseView(View):
    title = "Univers BRVM"
    subtitle = "Référentiel des actions cotées à la Bourse Régionale des Valeurs Mobilières"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.btn_sync = QPushButton("Synchroniser avec brvm.org")
        self.btn_sync.setObjectName("primary")
        self.btn_sync.clicked.connect(self.sync)
        self.btn_import = QPushButton("Importer un référentiel (CSV)…")
        self.btn_import.clicked.connect(self.import_referential)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Rechercher un symbole ou une société…")
        self.search.setMinimumWidth(280)
        self.search.textChanged.connect(self.refresh)
        self.sector = QComboBox()
        self.sector.addItem("Tous les secteurs", None)
        for s in Sector:
            self.sector.addItem(s.label, s)
        self.sector.currentIndexChanged.connect(self.refresh)
        self.country = QComboBox()
        self.country.addItem("Tous les pays", None)
        for c in Country:
            self.country.addItem(c.label, c)
        self.country.currentIndexChanged.connect(self.refresh)
        self.body.addWidget(hrow(self.search, self.sector, self.country))
        self.body.addWidget(hrow(self.btn_sync, self.btn_import))
        self.info = notice(
            "Source : pages officielles « Cours des actions » de www.brvm.org (liste des titres, "
            "secteurs, cours de la dernière séance). Le pays est lu dans le nom officiel publié. "
            "Les titres importés sont au statut « brut » jusqu'à validation par l'analyste.")
        self.body.addWidget(self.info)
        self.table = DataTable(HEADERS, stretch_column=1, formats={5: fmt_change})
        self.table.setMinimumHeight(520)
        self.body.addWidget(self.table, 1)

    def refresh(self) -> None:
        db = self.ctx.db
        secs = SecurityRepository(db).find(sector=self.sector.currentData(),
                                           country=self.country.currentData())
        q = self.search.text().strip().lower()
        if q:
            secs = [s for s in secs if q in s.symbol.lower() or q in s.name.lower()]
        fresh = {f.symbol: f for f in PriceRepository(db).freshness(
            [s.symbol for s in secs], self.ctx.today,
            self.ctx.settings.data_quality.stale_after_days)}
        snaps = SnapshotRepository(db)
        session = snaps.latest_session()
        change = ({r.code: r.change_pct for r in snaps.session(session, "action")}
                  if session else {})
        rows: list[list[object]] = []
        colors: dict[tuple[int, int], str] = {}
        for i, s in enumerate(secs):
            last = db.conn.execute("SELECT obs_date, close, volume FROM price_obs WHERE symbol=? "
                                   "ORDER BY obs_date DESC LIMIT 1", (s.symbol,)).fetchone()
            f = fresh[s.symbol]
            rows.append([s.symbol, s.name, s.sector.label if s.sector else "—", s.country.label,
                         float(last[1]) if last else None,
                         change.get(s.symbol),
                         date.fromisoformat(last[0]).strftime("%d/%m/%Y") if last else "—",
                         float(last[2]) if last and last[2] is not None else None,
                         f.state, s.status.value])
            colors[(i, 5)] = theme.change_color(change.get(s.symbol))
            colors[(i, 8)] = {"à jour": theme.GREEN, "ancienne": theme.AMBER}.get(f.state,
                                                                                theme.RED)
            colors[(i, 9)] = theme.GREEN if s.status.usable else theme.GREY_TEXT
        self.table.fill(rows, colors)

    # ------------------------------------------------------------------ actions
    def sync(self) -> None:
        if self.ctx.is_demo:
            QMessageBox.warning(self, "Mode démonstration",
                                "La synchronisation réelle est désactivée en mode démonstration.")
            return
        self.btn_sync.setEnabled(False)
        self.btn_sync.setText("Synchronisation en cours (≈ 1 min 20 s)…")
        ctx = self.ctx

        def job() -> BrvmSyncReport:
            with ctx.open_worker_db() as wdb:
                return sync_brvm(wdb, settings=ctx.settings, today=ctx.today)

        run_task(job, self._sync_done, self._sync_failed)

    def _sync_done(self, rep: BrvmSyncReport) -> None:
        self._reset_sync_button()
        details = "\n".join(f"• {w}" for w in rep.warnings[:20]) or "Aucun avertissement."
        QMessageBox.information(self, "Synchronisation BRVM", f"{rep.summary()}\n\n{details}")
        self.refresh()

    def _sync_failed(self, message: str) -> None:
        self._reset_sync_button()
        QMessageBox.critical(self, "Synchronisation BRVM impossible", message)

    def _reset_sync_button(self) -> None:
        self.btn_sync.setEnabled(True)
        self.btn_sync.setText("Synchroniser avec brvm.org")

    def import_referential(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Référentiel des sociétés cotées", "",
                                              "Fichiers CSV (*.csv)")
        if not path:
            return
        source, ok = QInputDialog.getText(self, "Source du référentiel",
                                          "Origine de ce fichier (obligatoire) :")
        if not ok or not source.strip():
            QMessageBox.warning(self, "Source manquante", "La source du fichier est obligatoire.")
            return
        try:
            rep = load_referential(self.ctx.db, Path(path), source_name=source.strip(),
                                   source_url=None, as_of=self.ctx.today)
        except Exception as exc:
            QMessageBox.critical(self, "Import refusé", str(exc))
            return
        msg = f"{rep.accepted} titre(s) chargé(s), {rep.rejected} rejeté(s)."
        if rep.errors:
            msg += "\n\nAucune ligne n'a été chargée (mode strict) :\n" + "\n".join(
                rep.errors[:20])
        QMessageBox.information(self, "Import du référentiel", msg)
        self.refresh()
