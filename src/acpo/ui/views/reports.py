"""Vue « Rapports financiers » : génération des rapports PDF et Excel."""

from __future__ import annotations

import re
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QWidget,
)

from acpo.core.enums import DataMode, Frequency
from acpo.core.errors import ACPOError
from acpo.persistence.repositories import PortfolioRepository
from acpo.quant.covariance import CovarianceMethod
from acpo.services.app_context import AppContext
from acpo.services.report_service import (
    ReportBundle,
    ReportRequest,
    build_report,
    portfolio_weights,
)
from acpo.ui import theme
from acpo.ui.views.base import View
from acpo.ui.views.risk import capital_spin, form_card, fpct, freq_combo, parse_shocks
from acpo.ui.widgets.common import DataTable, KpiCard, hrow, notice, section
from acpo.ui.workers import run_task

LAST = "__last__"


def safe_name(text: str) -> str:
    s = re.sub(r"[^\w\-]+", "_", text, flags=re.UNICODE).strip("_")
    return s[:60] or "rapport"


class ReportsView(View):
    title = "Rapports financiers"
    subtitle = "Rapports PDF et Excel à la charte ANNE CAPITAL ADVISORY"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.body.addWidget(notice(
            "Le rapport analyse une allocation : la dernière optimisation (ou le point choisi "
            "sur la frontière efficiente), les positions d'un portefeuille enregistré ou son "
            "allocation cible. Tous les chiffres sont recalculés à partir des données "
            "validées de la base ; rien n'est saisi à la main dans le rapport."))

        card, form = form_card()
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(lambda _i: self._source_changed())
        self.title_edit = QLineEdit("Rapport d'analyse de portefeuille")
        self.capital = capital_spin()
        self.freq = freq_combo()
        self.cov = QComboBox()
        for m in CovarianceMethod:
            self.cov.addItem(m.value, m.value)
        self.cov.setCurrentIndex(1)
        self.bench = QComboBox()
        for code in ("BRVM-C", "BRVM-30", "BRVM-PRES"):
            self.bench.addItem(code, code)
        self.bench.addItem("Aucun", None)
        self.shocks = QLineEdit("-10 ; -20 ; -30")
        self.market = QLineEdit("-20")
        self.with_frontier = QCheckBox("Inclure la frontière efficiente")
        self.with_frontier.setChecked(True)
        self.out_dir = QLineEdit(str(ctx.paths.reports))
        self.out_dir.setMinimumWidth(520)
        browse = QPushButton("Parcourir…")
        browse.clicked.connect(self._browse)
        form.addRow("Allocation analysée", self.source)
        form.addRow("Titre du rapport", self.title_edit)
        form.addRow("Capital de référence", self.capital)
        form.addRow("Fréquence des rendements", self.freq)
        form.addRow("Matrice de covariance", self.cov)
        form.addRow("Indice de référence (bêta)", self.bench)
        form.addRow("Chocs uniformes (%)", self.shocks)
        form.addRow("Choc de marché via bêta (%)", self.market)
        form.addRow("", self.with_frontier)
        form.addRow("Dossier de sortie", hrow(self.out_dir, browse, stretch_last=False))
        self.src_note = QLabel()
        self.src_note.setWordWrap(True)
        form.addRow("", self.src_note)
        self.btn_pdf = QPushButton("Générer le rapport PDF")
        self.btn_xls = QPushButton("Générer le classeur Excel")
        self.btn_both = QPushButton("Générer PDF + Excel")
        self.btn_both.setObjectName("primary")
        self.btn_pdf.clicked.connect(lambda: self.generate(pdf=True, xlsx=False))
        self.btn_xls.clicked.connect(lambda: self.generate(pdf=False, xlsx=True))
        self.btn_both.clicked.connect(lambda: self.generate(pdf=True, xlsx=True))
        form.addRow("", hrow(self.btn_both, self.btn_pdf, self.btn_xls, QWidget(),
                             stretch_last=True))
        self.body.addWidget(card)

        self.body.addWidget(section("Aperçu du dernier rapport"))
        self.k_ret = KpiCard("RENDEMENT ANNUALISÉ")
        self.k_vol = KpiCard("VOLATILITÉ")
        self.k_sharpe = KpiCard("SHARPE")
        self.k_var = KpiCard("VaR 95 % HISTORIQUE")
        self.body.addWidget(hrow(self.k_ret, self.k_vol, self.k_sharpe, self.k_var))
        self.reco = notice("Aucun rapport généré dans cette session.")
        self.body.addWidget(self.reco)
        self.alloc = DataTable(["Symbole", "Société", "Secteur", "Poids", "Part du risque"],
                               stretch_column=1, formats={3: fpct, 4: fpct})
        self.body.addWidget(self.alloc)

        self.body.addWidget(section("Fichiers générés"))
        self.files = QListWidget()
        self.files.setMinimumHeight(120)
        self.files.setStyleSheet(
            f"QListWidget {{ background: {theme.SURFACE}; color: {theme.TEXT}; "
            f"border: 1px solid {theme.LINE}; border-radius: 6px; padding: 4px; }}"
            f"QListWidget::item {{ padding: 6px; }}"
            f"QListWidget::item:selected {{ background: {theme.BLUE}; color: white; }}")
        self.files.itemDoubleClicked.connect(self._open_item)
        self.body.addWidget(self.files)
        b_open = QPushButton("Ouvrir le fichier")
        b_open.clicked.connect(lambda: self._open_item(self.files.currentItem()))
        b_dir = QPushButton("Ouvrir le dossier")
        b_dir.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(self.out_dir.text())))
        self.body.addWidget(hrow(b_open, b_dir, QWidget(), stretch_last=True))
        self.body.addStretch(1)
        self.last: ReportBundle | None = None

    # ------------------------------------------------------------------ sources
    def refresh(self) -> None:
        current = self.source.currentData()
        self.source.blockSignals(True)
        self.source.clear()
        if self.ctx.last_weights:
            self.source.addItem(f"Dernière optimisation : {self.ctx.last_weights_label}",
                                (LAST, 0))
        for r in PortfolioRepository(self.ctx.db).all():
            self.source.addItem(f"Portefeuille « {r.name} » — positions", ("pos", r.portfolio_id))
            if r.target:
                self.source.addItem(f"Portefeuille « {r.name} » — allocation cible",
                                    ("target", r.portfolio_id))
        idx = self.source.findData(current)
        self.source.setCurrentIndex(max(idx, 0))
        self.source.blockSignals(False)
        self._source_changed()

    def _source_changed(self) -> None:
        has = self.source.count() > 0
        for b in (self.btn_pdf, self.btn_xls, self.btn_both):
            b.setEnabled(has)
        if not has:
            self.src_note.setText("Aucune allocation disponible : lancez une optimisation ou "
                                  "créez un portefeuille dans « Mes portefeuilles ».")
            return
        kind, pid = self.source.currentData()
        if kind == "pos":
            try:
                _w, _src, mv = portfolio_weights(self.ctx.db, pid, self.ctx.today)
                self.capital.setValue(max(mv, 10_000))
                self.src_note.setText("Capital de référence = valeur actuelle des titres.")
            except ACPOError as exc:
                self.src_note.setText(str(exc))
        else:
            self.src_note.setText("")

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Dossier des rapports", self.out_dir.text())
        if d:
            self.out_dir.setText(d)

    def build_request(self) -> ReportRequest:
        if self.source.count() == 0:
            raise ValueError("Aucune allocation à analyser.")
        kind, pid = self.source.currentData()
        label = self.source.currentText()
        if kind == LAST:
            weights = dict(self.ctx.last_weights or {})
            src = f"Résultat de l'écran d'optimisation : {self.ctx.last_weights_label}."
            label = self.ctx.last_weights_label or "Allocation optimisée"
        else:
            weights, src, _mv = portfolio_weights(self.ctx.db, pid, self.ctx.today,
                                                  target=kind == "target")
        market_txt = self.market.text().strip()
        bench = self.bench.currentData()
        return ReportRequest(
            weights=weights, label=label, source=src, capital=self.capital.value(),
            frequency=Frequency(self.freq.currentData()),
            cov_method=CovarianceMethod(self.cov.currentData()), benchmark=bench,
            uniform_shocks=parse_shocks(self.shocks.text()) if self.shocks.text().strip()
            else (),
            market_shock=(parse_shocks(market_txt)[0] if market_txt and bench else None),
            with_frontier=self.with_frontier.isChecked(),
            title=self.title_edit.text().strip() or "Rapport d'analyse de portefeuille")

    # --------------------------------------------------------------- génération
    def generate(self, *, pdf: bool, xlsx: bool) -> None:
        try:
            req = self.build_request()
        except (ValueError, ACPOError) as exc:
            QMessageBox.warning(self, "Rapport", str(exc))
            return
        out = Path(self.out_dir.text())
        stem = f"ACPO_{safe_name(req.label)}_{datetime.now():%Y%m%d_%H%M%S}"
        if self.ctx.settings.data_mode is DataMode.DEMO:
            stem += "_DEMO"
        ctx = self.ctx
        for b in (self.btn_pdf, self.btn_xls, self.btn_both):
            b.setEnabled(False)

        def job() -> tuple[ReportBundle, list[Path]]:
            from acpo.reporting.excel import write_excel
            from acpo.reporting.pdf import write_pdf

            with ctx.open_worker_db() as wdb:
                bundle = build_report(wdb, ctx.settings, req)
            paths = []
            if pdf:
                paths.append(write_pdf(bundle, out / f"{stem}.pdf"))
            if xlsx:
                paths.append(write_excel(bundle, out / f"{stem}.xlsx"))
            return bundle, paths

        run_task(job, self._done, self._failed)

    def _idle(self) -> None:
        self._source_changed()

    def _failed(self, msg: str) -> None:
        self._idle()
        QMessageBox.warning(self, "Rapport impossible", msg)

    def _done(self, result: tuple[ReportBundle, list[Path]]) -> None:
        self._idle()
        bundle, paths = result
        self.show_bundle(bundle)
        for p in paths:
            it = QListWidgetItem(f"{p.name}   ({p.stat().st_size / 1024:.0f} Ko)")
            it.setData(256, str(p))
            self.files.insertItem(0, it)
        self.files.setCurrentRow(0)

    def show_bundle(self, b: ReportBundle) -> None:
        self.last = b
        m = {lab: v for lab, v, _k in b.metrics}
        ret = m.get("Rendement annualisé (historique)")
        self.k_ret.set(fpct(ret, 2, sign=True), "moyenne historique × N")
        self.k_vol.set(fpct(m.get("Volatilité annualisée")), "écart-type × √N")
        sh = m.get("Ratio de Sharpe")
        self.k_sharpe.set("—" if sh is None else f"{sh:.2f}".replace(".", ","),
                          "taux sans risque documenté" if sh is not None
                          else "taux sans risque non documenté")
        self.k_var.set(fpct(m.get("VaR historique 95 %")), "perte sur une période")
        items = "".join(f"<li>{escape(x)}</li>" for x in b.recommendations)
        warn = "".join(f"<li>{escape(x)}</li>" for x in b.warnings)
        self.reco.setText(f"<b>Recommandations quantitatives</b><ul>{items}</ul>"
                          + (f"<b>Avertissements</b><ul>{warn}</ul>" if warn else ""))
        a = b.allocation
        self.alloc.fill([[str(i), str(r["Société"]), str(r["Secteur"]), float(r["Poids"]),
                          float(r["Part du risque"])] for i, r in a.iterrows()])

    def _open_item(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(item.data(256))))
