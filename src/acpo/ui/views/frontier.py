"""Vue « Frontière efficiente » : courbe de Markowitz interactive (clic = composition)."""

from __future__ import annotations

from html import escape

from PySide6.QtWidgets import QCheckBox, QComboBox, QMessageBox, QPushButton, QSpinBox

from acpo.core.enums import Frequency
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.result import OptimizationResult
from acpo.quant.covariance import CovarianceMethod
from acpo.services.app_context import AppContext
from acpo.services.frontier_service import FrontierOutcome, FrontierRequest, run_frontier
from acpo.services.optimization_service import OptimizationRequest
from acpo.ui import charts
from acpo.ui.views.base import View
from acpo.ui.views.risk import _f2, capital_spin, form_card, fpct, freq_combo, pct_spin
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section
from acpo.ui.widgets.portfolio_editor import PortfolioEditor
from acpo.ui.workers import run_task


class FrontierView(View):
    title = "Frontière efficiente"
    subtitle = "Meilleur rendement espéré pour chaque niveau de risque (Markowitz)"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.outcome: FrontierOutcome | None = None
        self.selected: int | None = None
        self.status = notice("")
        self.body.addWidget(self.status)
        c1, f1 = form_card()
        self.capital = capital_spin()
        self.freq = freq_combo()
        self.cov = QComboBox()
        for cm in CovarianceMethod:
            self.cov.addItem(cm.value, cm.value)
        self.cov.setCurrentIndex(1)
        self.points = QSpinBox()
        self.points.setRange(5, 60)
        self.points.setValue(25)
        f1.addRow("Capital", self.capital)
        f1.addRow("Fréquence des rendements", self.freq)
        f1.addRow("Estimateur de covariance", self.cov)
        f1.addRow("Points de la frontière", self.points)
        c2, f2 = form_card()
        self.w_max = pct_spin(1, 100, 100.0)
        self.shorts = QCheckBox("Autoriser les positions courtes")
        self.sec_on = QCheckBox("Plafond par secteur")
        self.sec_max = pct_spin(1, 100, 40.0)
        self.sec_max.setEnabled(False)
        self.sec_on.toggled.connect(self.sec_max.setEnabled)
        self.user_on = QCheckBox("Placer mon portefeuille (saisi ci-dessous)")
        self.user_on.setChecked(True)
        f2.addRow("Poids maximal par titre", self.w_max)
        f2.addRow(self.shorts)
        f2.addRow(hrow(self.sec_on, self.sec_max))
        f2.addRow(self.user_on)
        self.body.addWidget(hrow(c1, c2, stretch_last=True))
        self.body.addWidget(section("Mon portefeuille (facultatif)"))
        self.editor = PortfolioEditor(ctx)
        self.editor.table.setMinimumHeight(170)
        self.body.addWidget(self.editor)
        self.run_btn = QPushButton("Tracer la frontière")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        self.body.addWidget(hrow(self.run_btn))
        self.warn = notice("", "warning")
        self.warn.hide()
        self.body.addWidget(self.warn)

        self.chart = charts.ChartCanvas(520)
        self.chart.mpl_connect("pick_event", self._picked)
        self.body.addWidget(ChartCard(
            "Frontière efficiente — cliquez sur un point", self.chart,
            "Chaque point bleu est un portefeuille vérifié optimal : aucun autre portefeuille "
            "admissible n'offre plus de rendement pour ce risque."))

        self.body.addWidget(section("Composition du portefeuille sélectionné"))
        self.sel_title = notice("Cliquez sur un point de la courbe ou sur une ligne du tableau.")
        self.body.addWidget(self.sel_title)
        self.k_ret = KpiCard("Rendement espéré")
        self.k_vol = KpiCard("Volatilité")
        self.k_sh = KpiCard("Ratio de Sharpe")
        self.k_n = KpiCard("Titres détenus")
        self.body.addWidget(hrow(self.k_ret, self.k_vol, self.k_sh, self.k_n, stretch_last=True))
        self.donut = charts.ChartCanvas(300)
        self.comp = DataTable(["Symbole", "Société", "Secteur", "Poids", "Montant (FCFA)"],
                              stretch_column=1, formats={3: fpct})
        self.comp.setMinimumHeight(280)
        self.body.addWidget(hrow(ChartCard("Répartition", self.donut), self.comp,
                                 stretch_last=True))
        self.use_btn = QPushButton("Analyser ce portefeuille (Gestion des risques, Monte Carlo)")
        self.use_btn.setEnabled(False)
        self.use_btn.clicked.connect(self._use)
        self.body.addWidget(hrow(self.use_btn))

        self.trans = charts.ChartCanvas(300)
        self.body.addWidget(ChartCard("Composition le long de la frontière", self.trans,
                                      "Comment l'allocation évolue quand on accepte plus de "
                                      "risque."))
        self.body.addWidget(section("Points de la frontière"))
        self.table = DataTable(["Rendement cible", "Rendement", "Volatilité", "Sharpe",
                                "Titres", "Statut"], stretch_column=5,
                               formats={0: fpct, 1: fpct, 2: fpct, 3: _f2})
        self.table.setMinimumHeight(260)
        self.table.cellClicked.connect(self._row_clicked)
        self.body.addWidget(self.table)
        self.body.addWidget(section("Portefeuilles remarquables"))
        self.marks = DataTable(["Portefeuille", "Rendement", "Volatilité", "Sharpe",
                                "Écart de volatilité à la frontière"], stretch_column=0,
                               formats={1: fpct, 2: fpct, 3: _f2, 4: fpct})
        self.marks.setMinimumHeight(180)
        self.body.addWidget(self.marks)
        self.notes = notice("")
        self.body.addWidget(self.notes)
        self.chart.empty("Lancez le calcul de la frontière.")
        self.trans.empty("Lancez le calcul de la frontière.")
        self.donut.empty("Aucune sélection.")

    def refresh(self) -> None:
        self.editor.refresh()
        n = len(self.editor.symbols())
        rf = self.ctx.settings.risk_free
        self.status.setText(
            (f"{n} titre(s) avec un historique suffisant. "
             + ("Taux sans risque renseigné : Sharpe maximal affiché." if rf.is_set and
                not rf.issues() else "Taux sans risque non renseigné : le portefeuille de "
                "Sharpe maximal ne sera pas calculé (Paramètres)."))
            if n else "Aucun historique suffisant : importez des cours dans « Données de "
            "marché ».")

    def build_request(self) -> FrontierRequest:
        cons = PortfolioConstraints(
            max_weight=self.w_max.value() / 100, long_only=not self.shorts.isChecked(),
            sector_max=self.sec_max.value() / 100 if self.sec_on.isChecked() else None)
        base = OptimizationRequest(capital=self.capital.value(), constraints=cons,
                                   frequency=Frequency(self.freq.currentData()),
                                   cov_method=CovarianceMethod(self.cov.currentData()))
        user = self.editor.raw_weights() if self.user_on.isChecked() else None
        return FrontierRequest(base, self.points.value(), user or None)

    def run(self) -> None:
        try:
            req = self.build_request()
        except ValueError as exc:
            QMessageBox.warning(self, "Saisie invalide", str(exc))
            return
        ctx = self.ctx
        self.run_btn.setEnabled(False)
        self.run_btn.setText("Calcul en cours…")

        def job() -> FrontierOutcome:
            with ctx.open_worker_db() as wdb:
                return run_frontier(wdb, ctx.settings, req)

        run_task(job, self._done, self._failed)

    def _idle(self) -> None:
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Tracer la frontière")

    def _failed(self, msg: str) -> None:
        self._idle()
        QMessageBox.warning(self, "Frontière impossible", msg)

    def _done(self, out: FrontierOutcome) -> None:
        self._idle()
        self.show_outcome(out)

    # ------------------------------------------------------------------ affichage

    def show_outcome(self, out: FrontierOutcome) -> None:
        self.outcome = out
        self.selected = None
        fr = out.frontier
        if out.warnings:
            self.warn.setText("<br>".join(f"• {escape(w)}" for w in out.warnings))
            self.warn.show()
        else:
            self.warn.hide()
        charts.draw_frontier(self.chart, fr, out.user, out.comparisons)
        wm = fr.weights_matrix()
        charts.draw_transition(self.trans, wm, [p.volatility or 0.0 for p in fr.efficient])
        rows: list[list[object]] = []
        colors: dict[tuple[int, int], str] = {}
        for i, (tg, p) in enumerate(zip(fr.targets, fr.points, strict=True)):
            rows.append([tg, "n.d." if p.expected_return is None else p.expected_return,
                         "n.d." if p.volatility is None else p.volatility,
                         "n.d." if p.sharpe is None else p.sharpe,
                         len(p.holdings) if p.weights is not None else 0, p.status.label])
            colors[(i, 5)] = "#22C55E" if p.is_optimal else "#F5B700"
        self.table.fill(rows, colors)
        marks: list[list[object]] = []
        for res in (fr.min_variance, fr.max_sharpe):
            if res is not None and res.weights is not None:
                marks.append([f"{res.method} — {res.status.label}", res.expected_return,
                              res.volatility, "n.d." if res.sharpe is None else res.sharpe,
                              0.0])
        for pp in [*out.comparisons, *([out.user] if out.user else [])]:
            gap = out.gap_to_frontier(pp)
            marks.append([pp.label, pp.expected_return, pp.volatility,
                          "n.d." if pp.sharpe is None else pp.sharpe,
                          "hors plage" if gap is None else gap])
        self.marks.fill(marks)
        notes = list(fr.notes) + list(out.problem.basis)
        if out.user is not None and (gap := out.gap_to_frontier(out.user)) is not None:
            notes.insert(0, f"À rendement égal, la frontière réduit la volatilité de votre "
                         f"portefeuille de {fpct(gap)} (points de volatilité annuelle).")
        self.notes.setText("<br>".join(f"• {escape(n)}" for n in notes))
        if fr.max_sharpe is not None and fr.max_sharpe.is_optimal:
            self.show_composition(fr.max_sharpe)
        elif fr.min_variance.is_optimal:
            self.show_composition(fr.min_variance)

    def _picked(self, event: object) -> None:
        artist = getattr(event, "artist", None)
        ind = getattr(event, "ind", None)
        if artist is None or ind is None or artist.get_gid() != "frontier" or not len(ind):
            return
        self.select(int(ind[0]))

    def _row_clicked(self, row: int, _col: int) -> None:
        if self.outcome is None:
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        target = item.data(0x0100)  # Qt.UserRole : rendement cible
        pts = self.outcome.frontier.points
        tgs = self.outcome.frontier.targets
        for t, p in zip(tgs, pts, strict=True):
            if abs(t - float(target)) < 1e-12:
                if p.is_optimal:
                    self.select(self.outcome.frontier.efficient.index(p))
                else:
                    self.sel_title.setText(f"Point non vérifié ({p.status.label}) : composition "
                                           "non présentée comme efficiente.")
                return

    def select(self, i: int) -> None:
        if self.outcome is None:
            return
        eff = self.outcome.frontier.efficient
        if not 0 <= i < len(eff):
            return
        self.selected = i
        o = self.outcome
        charts.draw_frontier(self.chart, o.frontier, o.user, o.comparisons, selected=i)
        self.show_composition(eff[i], f"Point {i + 1} sur {len(eff)} de la frontière")

    def show_composition(self, res: OptimizationResult, title: str | None = None) -> None:
        assert self.outcome is not None and res.weights is not None
        prob = self.outcome.problem
        h = res.holdings
        self.current = res
        self.sel_title.setText(f"{title or res.method} — {res.status.label}")
        self.k_ret.set(fpct(res.expected_return), "annuel (historique)")
        self.k_vol.set(fpct(res.volatility), "annuelle")
        self.k_sh.set("n.d." if res.sharpe is None else _f2(res.sharpe),
                      "" if res.sharpe is not None else "taux sans risque requis")
        self.k_n.set(str(len(h)), f"sur {len(prob.inp.symbols)} éligibles")
        charts.draw_donut(self.donut, h.sort_values(ascending=False), str(len(h)), "titres")
        cap = self.outcome.request.base.capital
        self.comp.fill([[str(s), prob.names.get(str(s), str(s)),
                         prob.sector_labels.get(str(s), ""), float(w),
                         f"{w * cap:,.0f}".replace(",", "\u202f")]
                        for s, w in h.sort_values(ascending=False).items()])
        self.use_btn.setEnabled(res.is_optimal)

    def _use(self) -> None:
        res = getattr(self, "current", None)
        if res is None or not res.is_optimal:
            return
        tot = float(res.holdings.sum())
        self.ctx.last_weights = {str(k): float(v) / tot for k, v in res.holdings.items()}
        self.ctx.last_weights_label = (f"Frontière efficiente — rendement "
                                       f"{fpct(res.expected_return)}, volatilité "
                                       f"{fpct(res.volatility)}")
        self.sel_title.setText("Portefeuille transmis : utilisez « Reprendre la dernière "
                               "optimisation » dans Gestion des risques ou Monte Carlo.")
