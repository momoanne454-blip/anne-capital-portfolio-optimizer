"""Vue « Optimisation du portefeuille » : paramètres, contraintes, résultat vérifié, comparaison."""

from __future__ import annotations

from html import escape

import pandas as pd
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from acpo.core.enums import Frequency, SolverStatus
from acpo.optim.black_litterman import BLParameters, View
from acpo.optim.compare import metrics_table, weights_table
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method
from acpo.optim.result import OptimizationResult
from acpo.quant.covariance import CovarianceMethod
from acpo.services.analytics_service import symbols_with_prices
from acpo.services.app_context import AppContext
from acpo.services.optimization_service import (
    LiquidityRule,
    OptimizationReport,
    OptimizationRequest,
    PreparedProblem,
    compare_methods,
    latest_market_caps,
    run_optimization,
)
from acpo.ui import charts
from acpo.ui.views.base import View as BaseView
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section
from acpo.ui.workers import run_task

DESCRIPTIONS = {
    Method.MIN_VARIANCE: "Portefeuille de risque minimal : minimise la variance w'Σw.",
    Method.TARGET_RETURN: "Markowitz : variance minimale pour un rendement annuel au moins égal "
                          "à la cible.",
    Method.MAX_SHARPE: "Maximise (Rp − Rf)/σp. Exige un taux sans risque daté et sourcé.",
    Method.MAX_RETURN: "Rendement espéré maximal sous une volatilité annuelle maximale.",
    Method.MIN_CVAR: "Minimise la perte moyenne des pires scénarios historiques "
                     "(Rockafellar-Uryasev).",
    Method.BLACK_LITTERMAN: "Combine l'équilibre de marché (capitalisations) et vos vues, puis "
                            "maximise le Sharpe. Paramètres obligatoirement justifiés.",
}


def _pct_spin(lo: float, hi: float, val: float, dec: int = 1) -> QDoubleSpinBox:
    sp = QDoubleSpinBox()
    sp.setRange(lo, hi)
    sp.setDecimals(dec)
    sp.setSuffix(" %")
    sp.setValue(val)
    return sp


def _card() -> tuple[QFrame, QFormLayout]:
    fr = QFrame()
    fr.setObjectName("card")
    lay = QFormLayout(fr)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setHorizontalSpacing(18)
    # Libellés au-dessus des champs quand la largeur manque (fenêtres étroites).
    lay.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    return fr, lay


def _opt(box: QCheckBox, *widgets: QWidget) -> QWidget:
    for w in widgets:
        w.setEnabled(False)
        box.toggled.connect(w.setEnabled)
    return hrow(box, *widgets)


def fpct(x: float | None, d: int = 2) -> str:
    return "n.d." if x is None else f"{x * 100:.{d}f} %".replace(".", ",")


def fnum(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}".replace(",", "\u202f").replace(".", ",")


class OptimizationView(BaseView):
    title = "Optimisation du portefeuille"
    subtitle = "Allocation optimale sous contraintes, vérifiée contrainte par contrainte"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.report: OptimizationReport | None = None
        self.status = notice("")
        self.body.addWidget(self.status)

        # --- méthode et données
        c1, f1 = _card()
        self.method = QComboBox()
        for m in Method:
            self.method.addItem(m.value, m.value)
        self.method.currentIndexChanged.connect(self._method_changed)
        self.method_help = QLabel()
        self.method_help.setObjectName("muted")
        self.method_help.setWordWrap(True)
        self.capital = QDoubleSpinBox()
        self.capital.setRange(10_000, 1e13)
        self.capital.setDecimals(0)
        self.capital.setGroupSeparatorShown(True)
        self.capital.setSuffix(" FCFA")
        self.capital.setValue(10_000_000)
        self.freq = QComboBox()
        for fq in (Frequency.WEEKLY, Frequency.MONTHLY, Frequency.DAILY):
            self.freq.addItem(fq.label, fq.value)
        self.cov = QComboBox()
        for cm in CovarianceMethod:
            self.cov.addItem(cm.value, cm.value)
        self.cov.setCurrentIndex(1)
        self.cvar_level = _pct_spin(80, 99.9, 95.0)
        f1.addRow("Méthode", self.method)
        f1.addRow("", self.method_help)
        f1.addRow("Capital à investir", self.capital)
        f1.addRow("Fréquence des rendements", self.freq)
        f1.addRow("Estimateur de covariance", self.cov)
        f1.addRow("Niveau de CVaR", self.cvar_level)

        # --- contraintes
        c2, f2 = _card()
        self.w_min = _pct_spin(0, 100, 0.0)
        self.w_min.setToolTip("S'applique aux titres détenus (un titre est absent ou au moins à "
                              "ce poids).")
        self.w_max = _pct_spin(0.1, 100, 30.0)
        self.sec_on = QCheckBox("Activer")
        self.sec_max = _pct_spin(1, 100, 40.0)
        self.nmin_on = QCheckBox("Min.")
        self.nmin = QSpinBox()
        self.nmin.setRange(1, 200)
        self.nmin.setValue(3)
        self.nmax_on = QCheckBox("Max.")
        self.nmax = QSpinBox()
        self.nmax.setRange(1, 200)
        self.nmax.setValue(10)
        self.shorts = QCheckBox("Autoriser les positions courtes")
        self.leverage = QCheckBox("Levier autorisé · exposition brute max.")
        self.gross = _pct_spin(100, 300, 130.0, 0)
        self.target_on = QCheckBox("Activer")
        self.target = _pct_spin(-50, 200, 15.0)
        self.vol_on = QCheckBox("Activer")
        self.vol = _pct_spin(1, 200, 20.0)
        f2.addRow("Pondération minimale par titre détenu", self.w_min)
        f2.addRow("Pondération maximale par titre", self.w_max)
        f2.addRow("Pondération maximale par secteur", _opt(self.sec_on, self.sec_max))
        f2.addRow("Nombre de titres", hrow(_opt(self.nmin_on, self.nmin),
                                           _opt(self.nmax_on, self.nmax)))
        f2.addRow("", self.shorts)
        f2.addRow("", _opt(self.leverage, self.gross))
        f2.addRow("Rendement cible annuel", _opt(self.target_on, self.target))
        f2.addRow("Volatilité maximale annuelle", _opt(self.vol_on, self.vol))

        # --- liquidité BRVM
        c3, f3 = _card()
        self.liq_on = QCheckBox("Plafonner chaque ligne selon la liquidité")
        self.part = _pct_spin(1, 100, 10.0)
        self.days = QDoubleSpinBox()
        self.days.setRange(1, 250)
        self.days.setDecimals(0)
        self.days.setValue(20)
        self.days.setSuffix(" séances")
        self.trade_on = QCheckBox("Exclure si échangé lors de moins de")
        self.trade_min = _pct_spin(1, 100, 50.0, 0)
        f3.addRow("", _opt(self.liq_on))
        f3.addRow("Part de la valeur quotidienne échangée", self.part)
        f3.addRow("Délai de constitution / liquidation", self.days)
        for w in (self.part, self.days):
            w.setEnabled(False)
            self.liq_on.toggled.connect(w.setEnabled)
        f3.addRow("", _opt(self.trade_on, self.trade_min, QLabel("des séances")))
        f3.addRow("", notice("Plafond d'un titre = part × valeur moyenne échangée par séance × "
                             "délai ÷ capital. Les paramètres sont les vôtres : aucun n'est "
                             "imposé par défaut."))

        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(16)
        g.addWidget(self._titled("Méthode et données", c1), 0, 0)
        g.addWidget(self._titled("Contraintes d'investissement", c2), 0, 1)
        g.addWidget(self._titled("Contraintes de liquidité (BRVM)", c3), 1, 0)
        g.addWidget(self._titled("Black-Litterman", self._bl_card()), 1, 1)
        self.body.addWidget(grid)

        self.run_btn = QPushButton("Optimiser")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        self.cmp_btn = QPushButton("Comparer toutes les méthodes")
        self.cmp_btn.clicked.connect(self.compare)
        self.body.addWidget(hrow(self.run_btn, self.cmp_btn))

        # --- résultats
        self.verdict = notice("")
        self.verdict.hide()
        self.body.addWidget(self.verdict)
        self.k_ret = KpiCard("Rendement espéré")
        self.k_vol = KpiCard("Volatilité")
        self.k_sharpe = KpiCard("Ratio de Sharpe")
        self.k_cvar = KpiCard("CVaR historique")
        self.k_n = KpiCard("Titres détenus")
        self.kpis = hrow(self.k_ret, self.k_vol, self.k_sharpe, self.k_cvar, self.k_n)
        self.body.addWidget(self.kpis)
        charts_row = QWidget()
        cg = QGridLayout(charts_row)
        cg.setContentsMargins(0, 0, 0, 0)
        cg.setSpacing(16)
        self.alloc_chart = charts.ChartCanvas(320)
        self.sector_chart = charts.ChartCanvas(320)
        cg.addWidget(ChartCard("Allocation", self.alloc_chart), 0, 0)
        cg.addWidget(ChartCard("Répartition sectorielle", self.sector_chart), 0, 1)
        self.body.addWidget(charts_row)
        self.alloc_title = section("Ordres à passer")
        self.body.addWidget(self.alloc_title)
        self.alloc = DataTable(["Symbole", "Société", "Secteur", "Poids cible %", "Cours (FCFA)",
                                "Actions", "Montant (FCFA)", "Frais (FCFA)", "Poids réel %",
                                "Plafond liquidité %"], stretch_column=1)
        self.alloc.setMinimumHeight(260)
        self.body.addWidget(self.alloc)
        self.alloc_note = QLabel()
        self.alloc_note.setObjectName("muted")
        self.alloc_note.setWordWrap(True)
        self.body.addWidget(self.alloc_note)
        self.body.addWidget(section("Vérification de la solution"))
        self.checks = DataTable(["Contrôle", "Résultat", "Détail"], stretch_column=2)
        self.checks.setMinimumHeight(220)
        self.body.addWidget(self.checks)
        self.basis = QLabel()
        self.basis.setObjectName("muted")
        self.basis.setWordWrap(True)
        self.body.addWidget(self.basis)

        self.body.addWidget(section("Comparaison des méthodes"))
        self.cmp_metrics = DataTable(["Méthode", "Statut", "Rendement %", "Volatilité %",
                                      "Sharpe", "CVaR %", "Titres", "Plus forte ligne %"],
                                     stretch_column=1)
        self.cmp_metrics.setMinimumHeight(220)
        self.body.addWidget(self.cmp_metrics)
        self.cmp_note = QLabel()
        self.cmp_note.setObjectName("muted")
        self.cmp_note.setWordWrap(True)
        self.body.addWidget(self.cmp_note)
        self.cmp_chart = charts.ChartCanvas(340)
        self.body.addWidget(ChartCard("Pondérations par méthode", self.cmp_chart,
                                      "Mêmes données et mêmes contraintes pour toutes les "
                                      "méthodes ; une méthode irréalisable n'apparaît pas."))
        self._clear_results()
        self._method_changed()

    # ------------------------------------------------------------------ construction

    @staticmethod
    def _titled(title: str, w: QWidget) -> QWidget:
        box = QWidget()
        from PySide6.QtWidgets import QVBoxLayout

        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addWidget(section(title))
        lay.addWidget(w)
        lay.addStretch(1)
        return box

    def _bl_card(self) -> QFrame:
        c, f = _card()
        self.tau = QDoubleSpinBox()
        self.tau.setRange(0.001, 1)
        self.tau.setDecimals(3)
        self.tau.setValue(0.05)
        self.tau_src = QLineEdit()
        self.tau_src.setPlaceholderText("Référence justifiant τ (obligatoire)")
        self.delta = QDoubleSpinBox()
        self.delta.setRange(0.01, 50)
        self.delta.setDecimals(2)
        self.delta.setValue(2.5)
        self.delta_src = QLineEdit()
        self.delta_src.setPlaceholderText("Source ou méthode d'estimation de δ (obligatoire)")
        self.caps_info = QLabel()
        self.caps_info.setWordWrap(True)
        self.caps_info.setObjectName("muted")
        self.views = QTableWidget(0, 3)
        self.views.setHorizontalHeaderLabels(["Titre", "Rdt attendu %", "Confiance %"])
        tip = self.views.horizontalHeaderItem(1)
        if tip is not None:
            tip.setToolTip("Rendement annuel attendu, en %")
        self.views.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.views.setMinimumHeight(120)
        add = QPushButton("Ajouter une vue")
        add.clicked.connect(self._add_view)
        rem = QPushButton("Retirer")
        rem.clicked.connect(lambda: self.views.removeRow(self.views.currentRow()))
        f.addRow("τ", self.tau)
        f.addRow("Justification de τ", self.tau_src)
        f.addRow("Aversion au risque δ", self.delta)
        f.addRow("Justification de δ", self.delta_src)
        f.addRow("Capitalisations", self.caps_info)
        f.addRow("Vues absolues", self.views)
        f.addRow("", hrow(add, rem))
        self._bl_widgets = [self.tau, self.tau_src, self.delta, self.delta_src, self.views, add,
                            rem]
        return c

    def _add_view(self) -> None:
        r = self.views.rowCount()
        self.views.insertRow(r)
        combo = QComboBox()
        for s, _n in symbols_with_prices(self.ctx.db):
            combo.addItem(s)
        self.views.setCellWidget(r, 0, combo)
        self.views.setItem(r, 1, QTableWidgetItem("15"))
        self.views.setItem(r, 2, QTableWidgetItem("50"))

    def _method_changed(self) -> None:
        m = Method(self.method.currentData())
        self.method_help.setText(DESCRIPTIONS[m])
        if m is Method.TARGET_RETURN:
            self.target_on.setChecked(True)
        if m is Method.MAX_RETURN:
            self.vol_on.setChecked(True)
        for w in self._bl_widgets:
            w.setEnabled(m is Method.BLACK_LITTERMAN)

    def refresh(self) -> None:
        avail = symbols_with_prices(self.ctx.db)
        deep = [s for s, n in avail if n >= self.ctx.settings.data_quality.min_observations]
        rf = self.ctx.settings.risk_free
        rf_txt = (f"Taux sans risque : {fpct(rf.annual_rate)} ({escape(rf.source)})."
                  if rf.is_set and not rf.issues() else
                  "Taux sans risque non renseigné : Sharpe maximal et Black-Litterman "
                  "indisponibles (Paramètres).")
        self.status.setText(f"{len(deep)} titre(s) avec un historique suffisant. {rf_txt}"
                            if avail else "Aucun historique de cours : importez des données "
                            "dans « Données de marché » avant d'optimiser.")
        caps, d, src = latest_market_caps(self.ctx.db, deep)
        self.caps_info.setText(
            f"{len(caps)}/{len(deep)} titres ont une capitalisation"
            + (f" (au {d:%d/%m/%Y}, {src})." if d else
               " : Black-Litterman indisponible tant qu'elles ne sont pas chargées."))

    # ------------------------------------------------------------------ requête

    def build_request(self) -> OptimizationRequest:
        cons = PortfolioConstraints(
            min_weight=self.w_min.value() / 100, max_weight=self.w_max.value() / 100,
            long_only=not self.shorts.isChecked(), allow_leverage=self.leverage.isChecked(),
            max_gross_exposure=self.gross.value() / 100 if self.leverage.isChecked() else 1.0,
            sector_max=self.sec_max.value() / 100 if self.sec_on.isChecked() else None,
            min_assets=self.nmin.value() if self.nmin_on.isChecked() else None,
            max_assets=self.nmax.value() if self.nmax_on.isChecked() else None,
            target_return=self.target.value() / 100 if self.target_on.isChecked() else None,
            max_volatility=self.vol.value() / 100 if self.vol_on.isChecked() else None)
        liq = LiquidityRule(
            participation_rate=self.part.value() / 100 if self.liq_on.isChecked() else None,
            liquidation_days=self.days.value() if self.liq_on.isChecked() else None,
            min_trading_ratio=self.trade_min.value() / 100 if self.trade_on.isChecked() else None)
        method = Method(self.method.currentData())
        bl = None
        if method is Method.BLACK_LITTERMAN:
            syms = [s for s, _ in symbols_with_prices(self.ctx.db)]
            caps, d, src = latest_market_caps(self.ctx.db, syms)
            views = []
            for r in range(self.views.rowCount()):
                combo = self.views.cellWidget(r, 0)
                q_item, c_item = self.views.item(r, 1), self.views.item(r, 2)
                if not isinstance(combo, QComboBox) or q_item is None or c_item is None:
                    continue
                try:
                    q = float(q_item.text().replace(",", ".")) / 100
                    conf = float(c_item.text().replace(",", ".")) / 100
                except ValueError:
                    continue
                views.append(View({combo.currentText(): 1.0}, q, conf, combo.currentText()))
            bl = BLParameters(self.tau.value(), self.tau_src.text().strip(), self.delta.value(),
                              self.delta_src.text().strip(), caps, d, src, tuple(views))
        return OptimizationRequest(method, self.capital.value(), cons,
                                   Frequency(self.freq.currentData()),
                                   CovarianceMethod(self.cov.currentData()),
                                   self.cvar_level.value() / 100, liq, bl)

    def _busy(self, on: bool) -> None:
        self.run_btn.setEnabled(not on)
        self.cmp_btn.setEnabled(not on)
        self.run_btn.setText("Optimisation en cours…" if on else "Optimiser")

    def run(self) -> None:
        req = self.build_request()
        ctx = self.ctx
        self._busy(True)

        def job() -> OptimizationReport:
            with ctx.open_worker_db() as wdb:
                return run_optimization(wdb, ctx.settings, req)

        run_task(job, self._done, self._failed)

    def compare(self) -> None:
        req = self.build_request()
        ctx = self.ctx
        self._busy(True)

        def job() -> tuple[list[OptimizationResult], PreparedProblem]:
            with ctx.open_worker_db() as wdb:
                return compare_methods(wdb, ctx.settings, req)

        run_task(job, self._compared, self._failed)

    def _failed(self, msg: str) -> None:
        self._busy(False)
        QMessageBox.warning(self, "Optimisation impossible", msg)

    # ------------------------------------------------------------------ affichage

    def _clear_results(self) -> None:
        for k in (self.k_ret, self.k_vol, self.k_sharpe, self.k_cvar, self.k_n):
            k.set("—", "")
        self.alloc_chart.empty("Lancez une optimisation.")
        self.sector_chart.empty("Lancez une optimisation.")
        self.cmp_chart.empty("Cliquez sur « Comparer toutes les méthodes ».")

    def _done(self, rep: OptimizationReport) -> None:
        self._busy(False)
        self.show_report(rep)

    def show_report(self, rep: OptimizationReport) -> None:
        self.report = rep
        res, prob = rep.result, rep.problem
        self.verdict.show()
        if res.is_optimal:
            self.verdict.setObjectName("success")
            text = (f"<b>{escape(res.status.label)}</b> — {escape(res.method)} : solveur "
                    f"{escape(res.solver)}, toutes les contraintes sont vérifiées.")
        elif res.weights is not None:
            self.verdict.setObjectName("warning")
            text = (f"<b>{escape(res.status.label)}</b> — cette allocation n'est pas présentée "
                    "comme optimale.")
        else:
            self.verdict.setObjectName("danger")
            text = f"<b>{escape(res.status.label)}</b> — aucune allocation."
        extra = res.reasons + res.messages + prob.warnings
        if extra:
            text += "<br>" + "<br>".join(f"• {escape(x)}" for x in extra[:12])
        self.verdict.setText(text)
        self.verdict.style().unpolish(self.verdict)
        self.verdict.style().polish(self.verdict)
        self.k_ret.set(fpct(res.expected_return), "annuel (estimation historique)")
        self.k_vol.set(fpct(res.volatility), "annuelle")
        self.k_sharpe.set("n.d." if res.sharpe is None else f"{res.sharpe:.2f}".replace(".", ","),
                          "taux sans risque requis" if res.sharpe is None else "")
        self.k_cvar.set(fpct(res.cvar), f"perte moyenne des {100 - rep.request.cvar_level * 100:g}"
                        " % pires périodes".replace(".", ","))
        self.k_n.set(str(len(res.holdings)) if res.weights is not None else "—",
                     f"sur {len(prob.inp.symbols)} éligibles")
        if res.weights is None:
            self.alloc_chart.empty("Aucune allocation.")
            self.sector_chart.empty("Aucune allocation.")
            self.alloc.fill([])
        else:
            h = res.holdings
            tot = float(h.sum())
            self.ctx.last_weights = {str(k): float(v) / tot for k, v in h.items()}
            self.ctx.last_weights_label = (f"{res.method} — {res.status.label}, "
                                           f"{len(h)} titres")
            charts.draw_allocation(self.alloc_chart, h)
            sec = h.groupby(lambda s: prob.sector_labels.get(str(s), "Non classé")).sum()
            charts.draw_donut(self.sector_chart, sec, str(len(sec)), "secteurs")
            self._fill_allocation(rep, h)
        self.checks.fill([[c.name, "OK" if c.ok else "ÉCHEC", c.detail] for c in res.checks],
                         {(i, 1): ("#22C55E" if c.ok else "#EF4444")
                          for i, c in enumerate(res.checks)})
        excl = [f"{s} : {why}" for s, why in prob.excluded.items()]
        self.basis.setText("Hypothèses : " + " ".join(prob.basis)
                           + ("\nTitres exclus : " + " ; ".join(excl) if excl else ""))

    def _fill_allocation(self, rep: OptimizationReport, h: pd.Series) -> None:
        prob, a = rep.problem, rep.allocation
        caps = prob.constraints.asset_caps
        rows = []
        table = (a.lines.astype(float).to_dict(orient="index") if a is not None else {})
        for s, w in h.items():
            sym = str(s)
            line = table.get(sym)
            rows.append([sym, prob.names.get(sym, sym), prob.sector_labels.get(sym, ""),
                         round(float(w) * 100, 2),
                         float(line["cours"]) if line is not None else "—",
                         int(line["actions"]) if line is not None else "—",
                         float(line["montant"]) if line is not None else "—",
                         (float(line["frais"]) if line is not None and a is not None
                          and a.fees is not None else "—"),
                         round(float(line["poids_reel"]) * 100, 2) if line is not None else "—",
                         round(caps[sym] * 100, 2) if sym in caps else "—"])
        self.alloc.fill(rows)
        if a is None:
            self.alloc_note.setText(rep.allocation_error or "Allocation en actions indisponible "
                                    "(positions courtes).")
            return
        fees = "non estimés" if a.fees is None else f"{fnum(a.fees)} FCFA"
        self.alloc_note.setText(
            f"Investi : {fnum(a.invested)} FCFA · frais : {fees} · liquidités restantes : "
            f"{fnum(a.cash_left)} FCFA. Cours retenus : dernier cours utilisable de chaque titre."
            + ("".join(f"\n• {n}" for n in a.notes)))

    def _compared(self, payload: tuple[list[OptimizationResult], PreparedProblem]) -> None:
        self._busy(False)
        results, _prob = payload
        mt = metrics_table(results)
        rows = []
        for name, r in mt.iterrows():
            def p(v: object) -> object:
                return "n.d." if v is None or pd.isna(v) else round(float(v) * 100, 2)  # type: ignore[arg-type]

            rows.append([str(name), r["Statut"], p(r["Rendement espéré"]), p(r["Volatilité"]),
                         "n.d." if r["Sharpe"] is None or pd.isna(r["Sharpe"])
                         else round(float(r["Sharpe"]), 3),
                         p(r["CVaR"]), "—" if pd.isna(r["Titres"]) else int(r["Titres"]),
                         p(r["Plus forte ligne"])])
        colors = {(i, 1): ("#22C55E" if res.status is SolverStatus.OPTIMAL else "#F5B700")
                  for i, res in enumerate(results)}
        self.cmp_metrics.fill(rows, colors)
        self.cmp_note.setText("\n".join(f"• {w}" for w in _prob.warnings
                                         if "non comparée" in w))
        charts.draw_comparison(self.cmp_chart, weights_table(
            [r for r in results if r.weights is not None]))
