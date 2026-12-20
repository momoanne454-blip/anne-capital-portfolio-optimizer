from __future__ import annotations

from dataclasses import replace
from datetime import date
from html import escape
from pathlib import Path

from PySide6.QtCore import QDate, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from acpo.core.config import MarketRules, RiskFreeRate, TransactionCosts
from acpo.core.enums import DataMode
from acpo.core.errors import ACPOError, ConfigurationError
from acpo.persistence.backup import backup, list_backups, restore
from acpo.services.app_context import AppContext
from acpo.services.demo_data import generate_demo_data
from acpo.ui import theme
from acpo.ui.views.base import View
from acpo.ui.widgets.common import hrow, notice, section


class SettingsView(View):
    title = "Paramètres"
    subtitle = "Hypothèses financières et seuils méthodologiques"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.body.addWidget(notice(
            "Aucun paramètre financier n'a de valeur par défaut : le taux sans risque et la "
            "limite de variation doivent être saisis avec leur source. Les calculs qui en "
            "dépendent (ratio de Sharpe, contrôle des variations) le signalent tant qu'ils "
            "ne sont pas renseignés."))
        self.body.addWidget(section("Taux sans risque"))
        f1 = self._form()
        self.rf_set = QCheckBox("Renseigné")
        self.rf_value = QDoubleSpinBox()
        self.rf_value.setRange(-5, 50)
        self.rf_value.setDecimals(3)
        self.rf_value.setSuffix(" %")
        self.rf_date = QDateEdit()
        self.rf_date.setCalendarPopup(True)
        self.rf_date.setDisplayFormat("dd/MM/yyyy")
        self.rf_source = QLineEdit()
        self.rf_source.setPlaceholderText("ex. Rendement moyen pondéré UMOA-Titres 12 mois, "
                                          "adjudication du …")
        f1.layout().addRow("", self.rf_set)  # type: ignore[union-attr]
        f1.layout().addRow("Taux annuel", self.rf_value)  # type: ignore[union-attr]
        f1.layout().addRow("Date", self.rf_date)  # type: ignore[union-attr]
        f1.layout().addRow("Source", self.rf_source)  # type: ignore[union-attr]
        self.body.addWidget(f1)

        self.body.addWidget(section("Règles de marché"))
        f2 = self._form()
        self.lim_set = QCheckBox("Renseignée")
        self.lim_value = QDoubleSpinBox()
        self.lim_value.setRange(0.1, 99)
        self.lim_value.setDecimals(2)
        self.lim_value.setSuffix(" %")
        self.lim_source = QLineEdit()
        self.lim_source.setPlaceholderText("Référence du règlement général de la BRVM en vigueur")
        f2.layout().addRow("", self.lim_set)  # type: ignore[union-attr]
        f2.layout().addRow("Limite de variation journalière", self.lim_value)  # type: ignore[union-attr]
        f2.layout().addRow("Source", self.lim_source)  # type: ignore[union-attr]
        self.body.addWidget(f2)

        self.body.addWidget(section("Barème de frais de transaction"))
        f4 = self._form()
        self.cost_set = QCheckBox("Barème renseigné (taux appliqués au montant négocié)")
        self.c_brok, self.c_exch, self.c_depo, self.c_tax = (
            self._pct_spin(), self._pct_spin(), self._pct_spin(), self._pct_spin(19.999))
        self.c_min = QDoubleSpinBox()
        self.c_min.setRange(0, 1e7)
        self.c_min.setDecimals(0)
        self.c_min.setSuffix(" FCFA")
        self.c_source = QLineEdit()
        self.c_source.setPlaceholderText("Ex. : grille tarifaire de la SGI, date")
        lay4 = f4.layout()
        assert isinstance(lay4, QFormLayout)
        lay4.addRow("", self.cost_set)
        lay4.addRow("Commission de la SGI (courtage)", self.c_brok)
        lay4.addRow("Commission BRVM", self.c_exch)
        lay4.addRow("Commission DC/BR", self.c_depo)
        lay4.addRow("Taxes sur commissions", self.c_tax)
        lay4.addRow("Frais minimum par ordre", self.c_min)
        lay4.addRow("Source", self.c_source)
        self.body.addWidget(f4)

        self.body.addWidget(section("Simulations"))
        f5 = self._form()
        self.seed_spin = QSpinBox()
        self.seed_spin.setRange(0, 2_000_000_000)
        lay5 = f5.layout()
        assert isinstance(lay5, QFormLayout)
        lay5.addRow("Graine aléatoire (Monte Carlo)", self.seed_spin)
        self.body.addWidget(f5)

        self.body.addWidget(section("Qualité des données"))
        f3 = self._form()
        self.stale = QSpinBox()
        self.stale.setRange(1, 365)
        self.stale.setSuffix(" jours")
        self.min_obs = QSpinBox()
        self.min_obs.setRange(10, 10000)
        f3.layout().addRow("Donnée « ancienne » au-delà de", self.stale)  # type: ignore[union-attr]
        f3.layout().addRow("Observations minimales par titre", self.min_obs)  # type: ignore[union-attr]
        self.body.addWidget(f3)

        for box, fields in ((self.rf_set, (self.rf_value, self.rf_date, self.rf_source)),
                            (self.lim_set, (self.lim_value, self.lim_source)),
                            (self.cost_set, (self.c_brok, self.c_exch, self.c_depo,
                                             self.c_tax, self.c_min, self.c_source))):
            for fw in fields:
                fw.setEnabled(False)
                box.toggled.connect(fw.setEnabled)

        self.body.addWidget(section("Mode de fonctionnement"))
        self.mode_label = notice("")
        self.body.addWidget(self.mode_label)
        self.btn_mode = QPushButton()
        self.btn_mode.clicked.connect(self.toggle_mode)
        self.btn_demo = QPushButton("Générer les données de démonstration")
        self.btn_demo.clicked.connect(self.make_demo)
        self.body.addWidget(hrow(self.btn_mode, self.btn_demo))

        self.body.addWidget(section("Sauvegarde et restauration"))
        self.body.addWidget(notice(
            "Une sauvegarde vérifiée est faite automatiquement au démarrage (au plus une par "
            "jour ; les 30 dernières sont conservées). Avant toute restauration, l'état actuel "
            "est lui-même sauvegardé. Copiez régulièrement le dossier des sauvegardes sur un "
            "autre support."))
        self.backups = QListWidget()
        self.backups.setMaximumHeight(150)
        self.backups.setStyleSheet(
            f"QListWidget {{ background: {theme.SURFACE}; color: {theme.TEXT}; "
            f"border: 1px solid {theme.LINE}; border-radius: 6px; }}"
            f"QListWidget::item:selected {{ background: {theme.BLUE}; color: white; }}")
        self.body.addWidget(self.backups)
        b_save = QPushButton("Sauvegarder maintenant")
        b_save.clicked.connect(self.backup_now)
        b_restore = QPushButton("Restaurer la sauvegarde sélectionnée…")
        b_restore.clicked.connect(self.restore_selected)
        b_dir = QPushButton("Ouvrir le dossier des sauvegardes")
        b_dir.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.ctx.paths.backups))))
        self.body.addWidget(hrow(b_save, b_restore, b_dir))

        self.body.addWidget(section("Aide"))
        b_guide = QPushButton("Ouvrir le guide d'utilisation (PDF)")
        b_guide.clicked.connect(self.open_guide)
        self.body.addWidget(hrow(b_guide))

        self.body.addWidget(section("Validation de l'installation"))
        self.body.addWidget(notice(
            "L'autotest exécute toute la chaîne de calcul (solveurs, optimisations, frontière, "
            "Monte Carlo, backtesting, rapports PDF/Excel, sauvegarde) sur des données de "
            "démonstration, dans un dossier temporaire : vos données ne sont ni lues ni "
            "modifiées."))
        self.btn_selftest = QPushButton("Lancer l'autotest")
        self.btn_selftest.clicked.connect(self.self_test)
        self.selftest_out = QLabel()
        self.selftest_out.setWordWrap(True)
        self.selftest_out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.addWidget(hrow(self.btn_selftest))
        self.body.addWidget(self.selftest_out)

        save = QPushButton("Enregistrer les paramètres")
        save.setObjectName("primary")
        save.clicked.connect(self.save)
        self.body.addWidget(hrow(save))
        self.body.addStretch(1)

    @staticmethod
    def _form() -> QFrame:
        fr = QFrame()
        fr.setObjectName("card")
        lay = QFormLayout(fr)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setHorizontalSpacing(24)
        return fr

    @staticmethod
    def _pct_spin(maximum: float = 10.0) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(0.0, maximum)
        sp.setDecimals(3)
        sp.setSingleStep(0.05)
        sp.setSuffix(" %")
        return sp

    def _load_backups(self) -> None:
        self.backups.clear()
        tag = "DEMO-" if self.ctx.is_demo else ""
        for p in list_backups(self.ctx.paths.backups):
            if ("DEMO-" in p.name) != bool(tag):
                continue
            it = QListWidgetItem(f"{p.name}   ({p.stat().st_size / 1024:.0f} Ko)")
            it.setData(256, str(p))
            self.backups.addItem(it)

    def open_guide(self) -> Path | None:
        from acpo.reporting.guide import build_guide, guide_source

        try:
            pdf = build_guide(guide_source(), self.ctx.paths.home / "GUIDE_UTILISATEUR.pdf")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Guide d'utilisation", f"Guide indisponible : {exc}")
            return None
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pdf)))
        return pdf

    def backup_now(self) -> None:
        try:
            p = backup(self.ctx.db, self.ctx.paths.backups)
        except ACPOError as exc:
            QMessageBox.warning(self, "Sauvegarde", str(exc))
            return
        self._load_backups()
        QMessageBox.information(self, "Sauvegarde", f"Sauvegarde vérifiée : {p.name}")

    def restore_selected(self) -> None:
        it = self.backups.currentItem()
        if it is None:
            QMessageBox.information(self, "Restauration", "Sélectionnez une sauvegarde.")
            return
        src = Path(str(it.data(256)))
        if QMessageBox.question(
                self, "Restauration",
                f"Remplacer la base actuelle par « {src.name} » ?\n\nL'état actuel sera "
                "d'abord sauvegardé.") != QMessageBox.StandardButton.Yes:
            return
        try:
            safety = restore(src, self.ctx.db, self.ctx.paths.backups)
        except ACPOError as exc:
            QMessageBox.warning(self, "Restauration refusée", str(exc))
            return
        self._load_backups()
        QMessageBox.information(self, "Restauration",
                                f"Base restaurée. État précédent conservé : {safety.name}.\n"
                                "Les écrans sont actualisés à leur prochaine ouverture.")

    def refresh(self) -> None:
        s = self.ctx.settings
        rf = s.risk_free
        self.rf_set.setChecked(rf.is_set)
        self.rf_value.setValue((rf.annual_rate or 0.0) * 100)
        d = rf.as_of or self.ctx.today
        self.rf_date.setDate(QDate(d.year, d.month, d.day))
        self.rf_source.setText(rf.source)
        lim = s.market.daily_price_limit
        self.lim_set.setChecked(lim is not None)
        self.lim_value.setValue((lim or 0.0) * 100)
        self.lim_source.setText(s.market.source)
        self.stale.setValue(s.data_quality.stale_after_days)
        self.min_obs.setValue(s.data_quality.min_observations)
        c = s.costs
        self.cost_set.setChecked(c.is_set)
        for sp, v in ((self.c_brok, c.brokerage_rate), (self.c_exch, c.exchange_fee_rate),
                      (self.c_depo, c.depository_fee_rate), (self.c_tax, c.tax_rate)):
            sp.setValue((v or 0.0) * 100)
        self.c_min.setValue(c.minimum_fee or 0.0)
        self.c_source.setText(c.source)
        self.seed_spin.setValue(s.random_seed)
        self._load_backups()
        demo = self.ctx.is_demo
        self.mode_label.setText(
            "Mode DÉMONSTRATION : base séparée, données fictives, signalées comme telles "
            "partout dans l'application." if demo else
            "Mode PRODUCTION : seules des données réelles (brvm.org, fichiers importés, saisie) "
            "sont utilisées. Le mode démonstration utilise une base séparée et ne la modifie "
            "jamais.")
        self.btn_mode.setText("Revenir au mode production" if demo
                              else "Passer en mode démonstration")
        self.btn_demo.setVisible(demo)
        pending = s.data_mode is not self.ctx.db.mode
        self.btn_mode.setEnabled(not pending)
        if pending:
            self.mode_label.setText(self.mode_label.text() + f" — Passage au mode « "
                                    f"{s.data_mode.value} » enregistré : relancez ACPO.")

    def save(self) -> None:
        s = self.ctx.settings
        rf = (RiskFreeRate(self.rf_value.value() / 100,
                           date.fromisoformat(self.rf_date.date().toString("yyyy-MM-dd")),
                           self.rf_source.text().strip())
              if self.rf_set.isChecked() else RiskFreeRate())
        market = (MarketRules(self.lim_value.value() / 100, self.lim_source.text().strip())
                  if self.lim_set.isChecked() else MarketRules())
        costs = (TransactionCosts(
            brokerage_rate=self.c_brok.value() / 100, exchange_fee_rate=self.c_exch.value() / 100,
            depository_fee_rate=self.c_depo.value() / 100, tax_rate=self.c_tax.value() / 100,
            minimum_fee=self.c_min.value() or None, source=self.c_source.text().strip())
            if self.cost_set.isChecked() else TransactionCosts())
        if self.cost_set.isChecked() and not costs.source:
            QMessageBox.warning(self, "Source manquante", "Indiquez la source du barème de frais.")
            return
        new = replace(s, risk_free=rf, market=market, costs=costs,
                      random_seed=self.seed_spin.value(),
                      data_quality=replace(s.data_quality, stale_after_days=self.stale.value(),
                                           min_observations=self.min_obs.value()))
        if self.lim_set.isChecked() and not market.source:
            QMessageBox.warning(self, "Source manquante",
                                "Indiquez la source de la limite de variation.")
            return
        try:
            self.ctx.save_settings(new)
        except ConfigurationError as exc:
            QMessageBox.warning(self, "Paramètres invalides", str(exc))
            return
        QMessageBox.information(self, "Paramètres", "Paramètres enregistrés.")

    def toggle_mode(self) -> None:
        target = DataMode.PRODUCTION if self.ctx.is_demo else DataMode.DEMO
        try:
            self.ctx.save_settings(replace(self.ctx.settings, data_mode=target))
        except ConfigurationError as exc:
            QMessageBox.warning(self, "Paramètres invalides", str(exc))
            return
        QMessageBox.information(self, "Mode de fonctionnement",
                                f"Mode « {target.value} » enregistré. Fermez puis relancez ACPO "
                                "pour l'appliquer.")
        self.refresh()

    def self_test(self) -> None:
        from acpo.services.self_test import SelfTestReport, run_self_test
        from acpo.ui.workers import run_task

        self.btn_selftest.setEnabled(False)
        self.selftest_out.setText("Autotest en cours…")

        def done(rep: SelfTestReport) -> None:
            self.btn_selftest.setEnabled(True)
            color = "#22C55E" if rep.ok else "#EF4444"
            self.selftest_out.setText(
                f"<pre style='color:{color}'>{escape(rep.format())}</pre>")

        def failed(msg: str) -> None:
            self.btn_selftest.setEnabled(True)
            self.selftest_out.setText(f"Autotest interrompu : {escape(msg)}")

        run_task(run_self_test, done, failed)

    def make_demo(self) -> None:
        try:
            n = generate_demo_data(self.ctx.db, end=self.ctx.today)
        except ACPOError as exc:
            QMessageBox.warning(self, "Démonstration", str(exc))
            return
        QMessageBox.information(self, "Démonstration",
                                f"{n} cours FICTIFS générés pour 8 sociétés fictives (« Démo … ») "
                                "et l'indice. Ouvrez « Analyse quantitative » et lancez "
                                "l'analyse.")
