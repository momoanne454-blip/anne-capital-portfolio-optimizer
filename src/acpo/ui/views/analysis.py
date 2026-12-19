"""Vue « Analyse quantitative » : indicateurs par titre et interprétation automatique."""

from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QLabel, QMessageBox, QWidget

from acpo.quant.analysis import AssetMetrics
from acpo.quant.interpretation import interpret
from acpo.services.analytics_service import AnalysisOutcome, symbols_with_prices
from acpo.services.app_context import AppContext
from acpo.ui import charts, theme
from acpo.ui.views.analysis_controls import AnalysisControls
from acpo.ui.views.base import View
from acpo.ui.widgets.common import ChartCard, DataTable, notice, section

PERIOD = {"J": "séance", "S": "semaine", "M": "mois"}
HEADERS = ["Symbole", "Obs.", "Rdt annualisé %", "Volatilité %", "Sharpe", "Sortino", "Bêta",
           "Alpha %", "Max DD %", "VaR 95 %", "CVaR 95 %", "VaR 99 %", "CVaR 99 %",
           "Skewness", "Kurtosis", "Perf. cumulée %", "Sans variation %"]


def _p(x: float | None) -> float | str:
    return "n.d." if x is None else round(x * 100, 2)


def _n(x: float | None) -> float | str:
    return "n.d." if x is None else round(x, 2)


def metrics_row(m: AssetMetrics) -> list[object]:
    return [m.symbol, m.n_obs, _p(m.mean_annual), _p(m.vol_annual), _n(m.sharpe),
            _n(m.sortino), _n(m.beta), _p(m.alpha_annual), _p(m.max_drawdown), _p(m.var95),
            _p(m.cvar95), _p(m.var99), _p(m.cvar99), _n(m.skewness), _n(m.excess_kurtosis),
            _p(m.cumulative), _p(m.zero_return_share)]


class AnalysisView(View):
    title = "Analyse quantitative"
    subtitle = "Rendement, risque et performance ajustée du risque, titre par titre"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.outcome: AnalysisOutcome | None = None
        self.controls = AnalysisControls(ctx, self.show_outcome, self.show_error)
        self.body.addWidget(self.controls.widget)
        self.status = notice("")
        self.body.addWidget(self.status)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setObjectName("muted")
        self.body.addWidget(self.notes)

        self.scatter = charts.ChartCanvas(340)
        self.body.addWidget(ChartCard("Rendement / risque annualisés", self.scatter,
                                      "Chaque point est un titre analysé. Point jaune : titre "
                                      "sélectionné dans le tableau."))
        self.body.addWidget(section("Indicateurs par titre"))
        self.table = DataTable(HEADERS)
        self.table.setMinimumHeight(300)
        self.table.itemSelectionChanged.connect(self.on_select)
        self.body.addWidget(self.table)

        self.detail_title = section("Détail du titre")
        self.body.addWidget(self.detail_title)
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(16)
        self.wealth = charts.ChartCanvas(320)
        self.dist = charts.ChartCanvas(320)
        self.card_wealth = ChartCard("Performance cumulée et drawdown", self.wealth)
        self.card_dist = ChartCard("Distribution des rendements", self.dist)
        g.addWidget(self.card_wealth, 0, 0)
        g.addWidget(self.card_dist, 0, 1)
        self.body.addWidget(grid)
        self.interp = DataTable(["Indicateur", "Interprétation"], stretch_column=1)
        self.interp.setWordWrap(True)
        self.interp.setMinimumHeight(380)
        self.body.addWidget(self.interp)
        self.excluded = DataTable(["Titre exclu", "Motif"], stretch_column=1)
        self.excluded.setMinimumHeight(160)
        self.body.addWidget(section("Titres exclus de l'analyse"))
        self.body.addWidget(self.excluded)
        self._set_empty()

    def _set_empty(self) -> None:
        self.scatter.empty("Lancez l'analyse pour afficher les titres.")
        self.wealth.empty("Sélectionnez un titre dans le tableau.")
        self.dist.empty("Sélectionnez un titre dans le tableau.")

    def refresh(self) -> None:
        if self.outcome is not None:
            return
        avail = symbols_with_prices(self.ctx.db)
        deep = [s for s, n in avail if n >= self.ctx.settings.data_quality.min_observations]
        if not avail:
            self.status.setText("Aucun historique de cours en base. Importez des historiques "
                                "(Excel ou CSV) dans « Données de marché » : la BRVM ne publie "
                                "en ligne que la dernière séance.")
        else:
            self.status.setText(f"{len(avail)} titres ont des cours en base, dont {len(deep)} "
                                "avec un historique suffisant. Choisissez la fréquence puis "
                                "lancez l'analyse.")

    def show_error(self, msg: str) -> None:
        QMessageBox.warning(self, "Analyse impossible", msg)

    def show_outcome(self, out: AnalysisOutcome) -> None:
        self.outcome = out
        res = out.result
        n = len(res.metrics)
        self.status.setText(f"{n} titre(s) analysé(s), {len(res.excluded)} exclu(s) — fréquence "
                            f"{res.frequency.label.lower()}."
                            + (f" Taux sans risque : {out.rf_source}." if out.rf_source else ""))
        self.notes.setText("\n".join(f"• {x}" for x in res.notes + out.warnings))
        rows = [metrics_row(m) for m in res.metrics.values()]
        colors: dict[tuple[int, int], str] = {}
        for i, m in enumerate(res.metrics.values()):
            colors[(i, 2)] = theme.change_color(m.mean_annual)
            colors[(i, 15)] = theme.change_color(m.cumulative)
            colors[(i, 8)] = theme.RED
        self.table.fill(rows, colors)
        self.excluded.fill([[s, why] for s, why in res.excluded.items()])
        charts.draw_risk_return(self.scatter, [(m.symbol, m.vol_annual, m.mean_annual)
                                               for m in res.metrics.values()])
        if n:
            self.table.selectRow(0)
        else:
            self._set_empty()
            self.interp.fill([])

    def on_select(self) -> None:
        if self.outcome is None:
            return
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        item = self.table.item(rows[0].row(), 0)
        if item is None:
            return
        sym = item.text()
        res = self.outcome.result
        m = res.metrics.get(sym)
        if m is None:
            return
        per = PERIOD[res.frequency.value]
        self.detail_title.setText(f"Détail du titre — {sym}")
        r = res.returns[sym].dropna()
        charts.draw_wealth_drawdown(self.wealth, r, sym, res.benchmark_returns,
                                    res.benchmark or "")
        charts.draw_return_distribution(self.dist, r, m.var95, m.cvar95, per)
        charts.draw_risk_return(self.scatter, [(x.symbol, x.vol_annual, x.mean_annual)
                                               for x in res.metrics.values()], highlight=sym)
        self.interp.fill([[k, v] for k, v in interpret(m, res)])
        self.interp.resizeRowsToContents()

