"""Vue « Backtesting » : stratégies testées sur l'historique, sans biais d'anticipation."""

from __future__ import annotations

from collections.abc import Callable
from html import escape

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
)

from acpo.backtest.engine import BacktestConfig, Strategy, WindowType
from acpo.core.enums import Frequency
from acpo.optim.constraints import PortfolioConstraints
from acpo.quant.covariance import CovarianceMethod
from acpo.services.app_context import AppContext
from acpo.services.backtest_service import BacktestOutcome, BacktestRequest, run_backtest_service
from acpo.ui import charts
from acpo.ui.views.base import View
from acpo.ui.views.risk import _f2, capital_spin, fnum, form_card, fpct, freq_combo, pct_spin
from acpo.ui.widgets.common import ChartCard, DataTable, hrow, notice, section
from acpo.ui.workers import run_task

COLS: list[tuple[str, str, Callable[[float], str]]] = [
        ("rendement_total", "Rendement total", fpct), ("rendement_annuel", "Annualisé", fpct),
        ("volatilite", "Volatilité", fpct), ("sharpe", "Sharpe", _f2),
        ("perte_max", "Perte max.", fpct), ("tracking_error", "Écart de suivi", fpct),
        ("ratio_information", "Ratio d'information", _f2), ("beta", "Bêta", _f2),
        ("rotation_moyenne", "Rotation moy. (achat initial inclus)", fpct),
        ("couts", "Coûts (FCFA)", fnum),
        ("valeur_finale", "Valeur finale (FCFA)", fnum)]


class BacktestView(View):
    title = "Backtesting"
    subtitle = "Stratégies rejouées sur l'historique, avec coûts, sans biais d'anticipation"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.outcome: BacktestOutcome | None = None
        self.status = notice("")
        self.body.addWidget(self.status)
        c1, f1 = form_card()
        self.checks: dict[Strategy, QCheckBox] = {}
        for s in Strategy:
            box = QCheckBox(s.value)
            box.setChecked(s in (Strategy.BUY_HOLD, Strategy.EQUAL_WEIGHT,
                                 Strategy.MIN_VARIANCE, Strategy.MAX_SHARPE))
            self.checks[s] = box
            f1.addRow(box)
        self.target = pct_spin(-50, 200, 15.0)
        f1.addRow("Rendement cible (Markowitz)", self.target)
        c2, f2 = form_card()
        self.freq = freq_combo()
        self.wtype = QComboBox()
        for wt in WindowType:
            self.wtype.addItem(wt.value, wt.value)
        self.win_len = QSpinBox()
        self.win_len.setRange(10, 520)
        self.win_len.setValue(52)
        self.win_len.setSuffix(" périodes")
        self.reb = QSpinBox()
        self.reb.setRange(1, 52)
        self.reb.setValue(4)
        self.reb.setSuffix(" périodes")
        self.cov = QComboBox()
        for cm in CovarianceMethod:
            self.cov.addItem(cm.value, cm.value)
        self.cov.setCurrentIndex(1)
        f2.addRow("Fréquence", self.freq)
        f2.addRow("Fenêtre d'estimation", self.wtype)
        f2.addRow("Longueur d'entraînement", self.win_len)
        f2.addRow("Rééquilibrage tous les", self.reb)
        f2.addRow("Estimateur de covariance", self.cov)
        c3, f3 = form_card()
        self.capital = capital_spin()
        self.w_max = pct_spin(1, 100, 40.0)
        self.costs = QCheckBox("Déduire les coûts de transaction (barème des Paramètres)")
        self.costs.setChecked(True)
        self.bench = QComboBox()
        self.bench.addItem("BRVM-C", "BRVM-C")
        self.bench.addItem("BRVM-30", "BRVM-30")
        self.bench.addItem("BRVM-PRES", "BRVM-PRES")
        self.bench.addItem("Aucun", None)
        f3.addRow("Capital initial", self.capital)
        f3.addRow("Poids maximal par titre", self.w_max)
        f3.addRow(self.costs)
        f3.addRow("Indice de référence", self.bench)
        hint = QLabel("Achat-conservation : équipondéré à la première date, jamais rééquilibré. "
                      "Variance minimale, Sharpe, CVaR et Markowitz utilisent le poids maximal.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        f3.addRow(hint)
        self.body.addWidget(hrow(c1, c2, c3, stretch_last=True))
        self.run_btn = QPushButton("Lancer le backtest")
        self.run_btn.setObjectName("primary")
        self.run_btn.clicked.connect(self.run)
        self.body.addWidget(hrow(self.run_btn))
        self.warn = notice("", "warning")
        self.warn.hide()
        self.body.addWidget(self.warn)
        self.body.addWidget(section("Résultats sur la période de test"))
        self.table = DataTable(["Stratégie", *[c[1] for c in COLS]],
                               formats={i + 1: c[2] for i, c in enumerate(COLS)})
        self.table.setMinimumHeight(220)
        self.body.addWidget(self.table)
        self.equity = charts.ChartCanvas(380)
        self.body.addWidget(ChartCard("Évolution de la valeur", self.equity,
                                      "Valeurs nettes de coûts ; trésorerie non rémunérée."))
        self.dd = charts.ChartCanvas(260)
        self.body.addWidget(ChartCard("Pertes depuis le plus haut (drawdown)", self.dd))
        self.pick = QComboBox()
        self.pick.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.pick.currentIndexChanged.connect(self._draw_weights)
        self.body.addWidget(hrow(QLabel("Allocation de la stratégie"), self.pick))
        self.wchart = charts.ChartCanvas(300)
        self.body.addWidget(ChartCard("Pondérations à chaque rééquilibrage", self.wchart))
        self.body.addWidget(section("Journal des opérations"))
        self.events = DataTable(["Date", "Stratégie", "Événement"], stretch_column=2)
        self.events.setMinimumHeight(200)
        self.body.addWidget(self.events)
        self.body.addWidget(section("Méthode, hypothèses et limites"))
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setObjectName("muted")
        self.body.addWidget(self.notes)
        for c in (self.equity, self.dd, self.wchart):
            c.empty("Lancez un backtest.")

    def refresh(self) -> None:
        from acpo.services.analytics_service import symbols_with_prices
        n = len(symbols_with_prices(self.ctx.db))
        self.status.setText(f"{n} titre(s) avec des cours en base. Le test commence après la "
                            "fenêtre d'entraînement ; chaque décision n'utilise que les données "
                            "connues à sa date." if n else "Aucun historique de cours : "
                            "importez des données dans « Données de marché ».")

    def build_request(self) -> BacktestRequest:
        strategies = [s for s, b in self.checks.items() if b.isChecked()]
        if not strategies:
            raise ValueError("Cochez au moins une stratégie.")
        cfg = BacktestConfig(
            strategies=strategies, periods_per_year=52, window=self.win_len.value(),
            window_type=WindowType(self.wtype.currentData()),
            rebalance_every=self.reb.value(),
            constraints=PortfolioConstraints(max_weight=self.w_max.value() / 100),
            cov_method=CovarianceMethod(self.cov.currentData()),
            target_return=(self.target.value() / 100
                           if self.checks[Strategy.TARGET_RETURN].isChecked() else None),
            capital=self.capital.value())
        return BacktestRequest(cfg, Frequency(self.freq.currentData()),
                               benchmark=self.bench.currentData(),
                               apply_costs=self.costs.isChecked())

    def run(self) -> None:
        try:
            req = self.build_request()
        except ValueError as exc:
            QMessageBox.warning(self, "Saisie invalide", str(exc))
            return
        ctx = self.ctx
        self.run_btn.setEnabled(False)
        self.run_btn.setText("Backtest en cours…")

        def job() -> BacktestOutcome:
            with ctx.open_worker_db() as wdb:
                return run_backtest_service(wdb, ctx.settings, req)

        run_task(job, self._done, self._failed)

    def _idle(self) -> None:
        self.run_btn.setEnabled(True)
        self.run_btn.setText("Lancer le backtest")

    def _failed(self, msg: str) -> None:
        self._idle()
        QMessageBox.warning(self, "Backtest impossible", msg)

    def _done(self, out: BacktestOutcome) -> None:
        self._idle()
        self.show_outcome(out)

    def show_outcome(self, out: BacktestOutcome) -> None:
        self.outcome = out
        res = out.result
        if out.warnings:
            self.warn.setText("<br>".join(f"• {escape(w)}" for w in out.warnings))
            self.warn.show()
        else:
            self.warn.hide()
        rows: list[list[object]] = []
        for name, r in out.metrics.iterrows():
            row: list[object] = [str(name)]
            for key, _l, _f in COLS:
                v = r.get(key)
                row.append("—" if v is None or v != v else float(v))
            rows.append(row)
        self.table.fill(rows)
        curves = {r.strategy.value: r.equity for r in res.results}
        bench = ((f"Indice {out.request.benchmark}", res.benchmark)
                 if res.benchmark is not None else None)
        charts.draw_equity(self.equity, curves, bench, res.test_start)
        charts.draw_drawdowns(self.dd, curves | ({bench[0]: bench[1]} if bench else {}))
        self.pick.blockSignals(True)
        self.pick.clear()
        self.pick.addItems(list(curves))
        self.pick.blockSignals(False)
        self._draw_weights()
        self.events.fill([[f"{e.date:%d/%m/%Y}", e.strategy, e.message] for e in res.events]
                         or [["—", "—", "Aucun incident : tous les rééquilibrages ont été "
                              "effectués avec des allocations vérifiées."]])
        self.notes.setText("\n".join(f"• {n}" for n in res.notes))

    def _draw_weights(self) -> None:
        if self.outcome is None:
            return
        name = self.pick.currentText()
        for r in self.outcome.result.results:
            if r.strategy.value == name:
                charts.draw_weights_history(self.wchart, r.weights,
                                            self.outcome.result.end)
