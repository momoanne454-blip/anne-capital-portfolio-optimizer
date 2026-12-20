from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QInputDialog, QMessageBox, QPushButton

from acpo.data.importers.prices import write_price_template
from acpo.persistence.repositories import ImportBatchRepository
from acpo.services.app_context import AppContext
from acpo.services.market_data_service import import_price_file
from acpo.ui.views.base import View
from acpo.ui.widgets.common import DataTable, hrow, notice, section


def _d(iso: str | None) -> str:
    """Date ISO de la base (« 2026-12-18 ») au format affiché partout : 18/12/2026."""
    if not iso:
        return "—"
    try:
        return date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return iso


def _dt(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso.replace("T", " ")


class MarketDataView(View):
    title = "Données de marché"
    subtitle = "Import, validation et traçabilité des historiques de cours"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        b_import = QPushButton("Importer des cours (CSV / Excel)…")
        b_import.setObjectName("primary")
        b_import.clicked.connect(self.import_file)
        b_tpl = QPushButton("Enregistrer le modèle d'import…")
        b_tpl.clicked.connect(self.save_template)
        self.body.addWidget(hrow(b_import, b_tpl))
        self.body.addWidget(notice(
            "Chaque ligne est contrôlée : les erreurs bloquantes sont rejetées, les anomalies "
            "possibles (saut de cours, limite de variation, week-end, volume incohérent) sont "
            "enregistrées au statut « brut » et exclues des calculs jusqu'à validation. "
            "Double-cliquez sur un lot pour voir son rapport."))
        self.body.addWidget(section("Couverture des historiques par titre"))
        self.coverage = DataTable(["Symbole", "Observations", "Première séance",
                                   "Dernière séance", "Validées", "À contrôler", "Estimées"])
        self.coverage.setMinimumHeight(300)
        self.body.addWidget(self.coverage)
        self.body.addWidget(section("Journal des imports"))
        self.batches = DataTable(["Lot", "Date", "Source", "Fichier", "Lues", "Acceptées",
                                  "Rejetées"])
        self.batches.setMinimumHeight(220)
        self.batches.cellDoubleClicked.connect(self.show_batch)
        self.body.addWidget(self.batches)

    def refresh(self) -> None:
        rows = self.ctx.db.conn.execute(
            "SELECT symbol, COUNT(*), MIN(obs_date), MAX(obs_date), "
            "SUM(status IN ('valide','corrige')), SUM(status='brut'), SUM(status='estime') "
            "FROM price_obs GROUP BY symbol ORDER BY symbol").fetchall()
        self.coverage.fill([[r[0], r[1], _d(r[2]), _d(r[3]), r[4], r[5], r[6]] for r in rows])
        srcs = {r[0]: r[1] for r in self.ctx.db.conn.execute(
            "SELECT source_id, name FROM data_source")}
        self.batches.fill([[b.batch_id, _dt(b.imported_at),
                            srcs.get(b.source_id, b.source_id), b.file_name or "—",
                            b.rows_read, b.rows_accepted, b.rows_rejected]
                           for b in ImportBatchRepository(self.ctx.db).find()])

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Historique de cours", "",
                                              "Données (*.csv *.xlsx)")
        if not path:
            return
        source, ok = QInputDialog.getText(self, "Source des données",
                                          "Origine de ces cours (ex. bulletins officiels BRVM, "
                                          "export SGI…) :")
        if not ok or not source.strip():
            QMessageBox.warning(self, "Source manquante", "La source des données est obligatoire.")
            return
        try:
            rep = import_price_file(self.ctx.db, Path(path), source_name=source.strip(),
                                    settings=self.ctx.settings, today=self.ctx.today)
        except Exception as exc:
            QMessageBox.critical(self, "Import refusé", str(exc))
            return
        issues = [str(i) for i in rep.validation.rejected[:15]]
        issues += [str(i) for i in rep.validation.warnings[:15]]
        QMessageBox.information(self, "Import terminé",
                                rep.summary() + ("\n\n" + "\n".join(issues) if issues else ""))
        self.refresh()

    def save_template(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Modèle d'import", "modele_cours_acpo.xlsx",
                                              "Excel (*.xlsx);;CSV (*.csv)")
        if path:
            write_price_template(Path(path))

    def show_batch(self, row: int, _col: int) -> None:
        item = self.batches.item(row, 0)
        if item is None:
            return
        batch_id = item.data(Qt.ItemDataRole.UserRole)  # le texte affiché peut être « 1 234 »
        b = ImportBatchRepository(self.ctx.db).get(int(batch_id))
        if b is None:
            return
        try:
            rep = json.loads(b.report) if b.report else {}
        except json.JSONDecodeError:
            rep = {"rapport": b.report}
        lines = [f"Rejets : {len(rep.get('rejets', []))}", *rep.get("rejets", [])[:30]]
        lines += [f"\nAvertissements : {len(rep.get('avertissements', []))}"]
        lines += rep.get("avertissements", [])[:30]
        QMessageBox.information(self, f"Lot n° {b.batch_id}", "\n".join(lines))
