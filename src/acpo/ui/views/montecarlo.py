"""Vue « Simulation Monte Carlo » : distribution de la valeur future d'un portefeuille."""

from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QComboBox, QLabel, QMessageBox, QPushButton, QSpinBox

from acpo.core.enums import Frequency
from acpo.risk.montecarlo import ASSUMPTIONS, LIMITS, MCConfig, MCModel, MCResult
from acpo.services.app_context import AppContext
from acpo.services.risk_service import run_montecarlo
from acpo.ui import charts
from acpo.ui.views.base import View
from acpo.ui.views.risk import UNITS, capital_spin, fnum, form_card, fpct, freq_combo
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section
from acpo.ui.widgets.portfolio_editor import PortfolioEditor
from acpo.ui.workers import run_task

MODEL_HELP = {
    MCModel.BOOTSTRAP: "Rejoue des dates historiques tirées au hasard : aucune hypothèse de loi.",
    MCModel.BLOCK: "Rejoue des blocs de périodes consécutives : conserve l'inertie des cours.",
    MCModel.STUDENT: "Loi à queues épaisses calibrée sur l'historique.",
    MCModel.NORMAL: "Loi normale : référence pédagogique, sous-estime les krachs.",
}


class MonteCarloView(View):
    title = "Simulation Monte Carlo"
    subtitle = "Milliers de trajectoires possibles du portefeuille, hypothèses affichées"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.result: MCResult | None = None
        self.capital_used = 0.0
        self.status = notice("")
        self.body.addWidget(self.status)
        self.body.addWidget(section("Portefeuille simulé"))
        self.editor = PortfolioEditor(ctx)
        self.body.addWidget(self.editor)

        c1, f1 = form_card()
        self.model = QComboBox()
        for m in (MCModel.BOOTSTRAP, MCModel.BLOCK, MCModel.STUDENT, MCModel.NORMAL):
            self.model.addItem(m.value, m.value)
        self.model.currentIndexChanged.connect(self._model_changed)
        self.model_help = QLabel()
        self.model_help.setObjectName("muted")
        self.model_help.setWordWrap(True)
        self.freq = freq_combo()
        self.freq.currentIndexChanged.connect(self._freq_changed)
        self.horizon = QSpinBox()
        self.horizon.setRange(1, 2600)
        self.horizon.setValue(52)
        self.horizon.setSuffix(" semaines")
        self.paths = QSpinBox()
        self.paths.setRange(500, 100_000)
        self.paths.setSingleStep(1000)
        self.paths.setValue(10_000)
        self.paths.setGroupSeparatorShown(True)
        self.block = QSpinBox()
        self.block.setRange(2, 52)
        self.block.setValue(4)
        self.capital = capital_spin()
        self.seed = QLabel()
        self.seed.setObjectName("muted")
        f1.addRow("Modèle", self.model)
        f1.addRow("", self.model_help)
        f1.addRow("Fréquence des rendements", self.freq)
        f1.addRow("Horizon (périodes)", self.horizon)
        f1.addRow("Nombre de trajectoires", self.paths)
        f1.addRow("Longueur des blocs", self.block)
        f1.addRow("Capital initial", self.capital)
        f1.addRow("Graine aléatoire", self.seed)
        self.body.addWidget(c1)
        self.run_btn = QPushButton("Lancer la simulation")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        self.body.addWidget(hrow(self.run_btn))

        self.k_med = KpiCard("Valeur médiane à l'horizon")
        self.k_mean = KpiCard("Rendement moyen simulé")
        self.k_loss = KpiCard("Probabilité de perte")
        self.k_var95 = KpiCard("VaR 95 % à l'horizon")
        self.k_cvar95 = KpiCard("CVaR 95 % à l'horizon")
        self.k_var99 = KpiCard("VaR 99 % à l'horizon")
        self.body.addWidget(hrow(self.k_med, self.k_mean, self.k_loss, self.k_var95,
                                 self.k_cvar95, self.k_var99, stretch_last=True))
        self.fan_chart = charts.ChartCanvas(360)
        self.body.addWidget(ChartCard("Éventail des valeurs simulées", self.fan_chart,
                                      "Zones : intervalles de quantiles des trajectoires. Ce "
                                      "n'est pas une prévision mais une plage de scénarios."))
        self.hist_chart = charts.ChartCanvas(300)
        self.body.addWidget(ChartCard("Distribution du rendement à l'horizon", self.hist_chart,
                                      "En rouge : les 5 % de trajectoires les plus défavorables."))
        self.body.addWidget(section("Statistiques de la simulation"))
        self.stats = DataTable(["Indicateur", "Rendement", "Montant (FCFA)"], stretch_column=0)
        self.stats.setMinimumHeight(300)
        self.body.addWidget(self.stats)
        self.body.addWidget(section("Hypothèses et limites du modèle"))
        self.hyp = QLabel()
        self.hyp.setWordWrap(True)
        self.hyp.setObjectName("muted")
        self.body.addWidget(self.hyp)
        self._model_changed()
        self._clear()

    def _model_changed(self) -> None:
        m = MCModel(self.model.currentData())
        self.model_help.setText(MODEL_HELP[m])
        self.block.setEnabled(m is MCModel.BLOCK)
        self.hyp.setText(self._hyp_text(m, None))

    def _freq_changed(self) -> None:
        fq = Frequency(self.freq.currentData())
        self.horizon.setSuffix(f" {UNITS[fq]}")
        self.horizon.setValue({Frequency.WEEKLY: 52, Frequency.MONTHLY: 12,
                               Frequency.DAILY: 250}[fq])

    @staticmethod
    def _hyp_text(m: MCModel, res: MCResult | None) -> str:
        lines = ["Hypothèses :"] + [f"• {a}" for a in (res.assumptions if res else
                                                     ASSUMPTIONS[m])]
        lines += ["Limites :"] + [f"• {x}" for x in (res.limits if res else LIMITS[m])]
        return "\n".join(lines)

    def _clear(self) -> None:
        for k in (self.k_med, self.k_mean, self.k_loss, self.k_var95, self.k_cvar95,
                  self.k_var99):
            k.set("—", "")
        self.fan_chart.empty("Lancez une simulation.")
        self.hist_chart.empty("Lancez une simulation.")

    def refresh(self) -> None:
        self.editor.refresh()
        self.seed.setText(f"{self.ctx.settings.random_seed} (Paramètres) — même graine, mêmes "
                          "résultats.")
        n = len(self.editor.symbols())
        self.status.setText(
            f"{n} titre(s) disposent d'un historique suffisant. La simulation part des "
            "rendements historiques observés : elle ne contient aucune donnée inventée."
            if n else "Aucun historique de cours suffisant : importez des données dans "
            "« Données de marché ».")

    def run(self) -> None:
        try:
            weights = self.editor.raw_weights()
        except ValueError as exc:
            QMessageBox.warning(self, "Saisie invalide", str(exc))
            return
        cfg = MCConfig(MCModel(self.model.currentData()), horizon=self.horizon.value(),
                       n_paths=self.paths.value(), seed=self.ctx.settings.random_seed,
                       block_size=self.block.value())
        fq = Frequency(self.freq.currentData())
        ctx = self.ctx
        self.capital_used = self.capital.value()
        self.run_btn.setEnabled(False)
        self.run_btn.setText("Simulation en cours…")

        def job() -> MCResult:
            with ctx.open_worker_db() as wdb:
                return run_montecarlo(wdb, ctx.settings, weights, cfg, fq)

        run_task(job, self._done, self._failed)

    def _idle(self) -> None:
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Lancer la simulation")

    def _failed(self, msg: str) -> None:
        self._idle()
        QMessageBox.warning(self, "Simulation impossible", msg)

    def _done(self, res: MCResult) -> None:
        self._idle()
        self.show_result(res, self.capital_used)

    def show_result(self, res: MCResult, capital: float) -> None:
        self.result = res
        cfg = res.config
        unit = UNITS[Frequency(self.freq.currentData())]
        self.k_med.set(f"{fnum(capital * (1 + res.median) / 1e6, 2)} M",
                       f"FCFA, soit {fpct(res.median, 1, sign=True)}")
        self.k_mean.set(fpct(res.mean, 1, sign=True), f"sur {cfg.horizon} {unit}")
        self.k_loss.set(fpct(res.prob_loss, 1), "trajectoires sous le capital initial",
                        "#F5B700")
        for k, v, pct in ((self.k_var95, res.var95, 5), (self.k_cvar95, res.cvar95, 5),
                          (self.k_var99, res.var99, 1)):
            if v >= 0:
                k.set(fpct(v, 1), f"perte ≈ {fnum(v * capital)} FCFA", "#EF4444")
            else:   # le scénario défavorable reste un gain : pas de perte à ce seuil
                k.set("Aucune perte", f"les {pct} % pires trajectoires gagnent encore "
                      f"{fpct(-v, 1)}", "#22C55E")
        charts.draw_fan(self.fan_chart, res.fan, capital, unit)
        charts.draw_terminal_hist(self.hist_chart, res.terminal, res.var95, res.cvar95)
        t = res.terminal
        q = {p: float(np.percentile(t, p)) for p in (1, 5, 25, 50, 75, 95, 99)}
        rows: list[list[object]] = [
            ["Rendement moyen", fpct(res.mean, 2, True), fnum(res.mean * capital)],
            ["Rendement médian", fpct(res.median, 2, True), fnum(res.median * capital)]]
        rows += [[f"Quantile {p} %", fpct(v, 2, True), fnum(v * capital)] for p, v in q.items()]
        rows += [["VaR 95 % (perte ; négatif = gain)", fpct(res.var95),
                  fnum(res.var95 * capital)],
                 ["CVaR 95 % (perte moyenne au-delà)", fpct(res.cvar95),
                  fnum(res.cvar95 * capital)],
                 ["VaR 99 % (perte ; négatif = gain)", fpct(res.var99),
                  fnum(res.var99 * capital)],
                 ["CVaR 99 % (perte moyenne au-delà)", fpct(res.cvar99),
                  fnum(res.cvar99 * capital)],
                 ["Probabilité de perte", fpct(res.prob_loss, 1), "—"],
                 ["Trajectoires simulées", fnum(cfg.n_paths), "—"],
                 ["Périodes historiques utilisées", fnum(res.n_hist), "—"]]
        if res.dof is not None:
            rows.append(["Degrés de liberté (Student)", f"{res.dof:.1f}".replace(".", ","), "—"])
        self.stats.fill(rows)
        self.hyp.setText(self._hyp_text(cfg.model, res))
