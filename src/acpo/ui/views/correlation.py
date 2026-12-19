"""Vue « Matrice de corrélation » : corrélations, covariance et diagnostics numériques."""

from __future__ import annotations

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QComboBox, QHeaderView, QLabel, QMessageBox

from acpo.services.analytics_service import AnalysisOutcome
from acpo.services.app_context import AppContext
from acpo.ui import charts, theme
from acpo.ui.views.analysis_controls import AnalysisControls
from acpo.ui.views.base import View
from acpo.ui.widgets.common import ChartCard, DataTable, KpiCard, hrow, notice, section


def _cov_fmt(v: float) -> str:
    return f"{v:.5f}".replace(".", ",")


ESTIMATED = "Corrélation de l'estimateur (utilisée par l'optimiseur)"
PAIRWISE = "Corrélation par paires (descriptive)"


def top_pairs(corr: pd.DataFrame, common: pd.DataFrame, k: int = 10) -> list[list[object]]:
    out: list[tuple[float, str, str, int]] = []
    cols = [str(c) for c in corr.columns]
    c_arr = corr.to_numpy(dtype=float)
    n_arr = common.to_numpy(dtype=float)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            v = float(c_arr[i, j])
            if np.isfinite(v):
                out.append((v, cols[i], cols[j], int(n_arr[i, j])))
    out.sort(key=lambda t: t[0], reverse=True)
    pick = out[:k] + [x for x in out[-k:] if x not in out[:k]]
    return [[a, b, round(v, 3), n] for v, a, b, n in pick]


class CorrelationView(View):
    title = "Matrice de corrélation"
    subtitle = "Dépendances entre titres et matrice de variance-covariance"

    def __init__(self, ctx: AppContext) -> None:
        super().__init__(ctx)
        self.outcome: AnalysisOutcome | None = None
        self.controls = AnalysisControls(ctx, self.show_outcome, self.show_error,
                                         with_benchmark=False, with_cov=True)
        self.body.addWidget(self.controls.widget)
        self.body.addWidget(notice(
            "La matrice transmise à l'optimiseur est estimée sur les dates communes à tous les "
            "titres (toujours semi-définie positive). Ledoit-Wolf et OAS « rétrécissent » la "
            "matrice d'échantillon pour réduire l'erreur d'estimation quand l'historique est "
            "court. La corrélation par paires n'est qu'un indicateur descriptif."))
        self.k_assets = KpiCard("Titres")
        self.k_obs = KpiCard("Dates communes")
        self.k_cond = KpiCard("Conditionnement κ")
        self.k_shrink = KpiCard("Rétrécissement")
        self.body.addWidget(hrow(self.k_assets, self.k_obs, self.k_cond, self.k_shrink))
        self.diag = QLabel()
        self.diag.setWordWrap(True)
        self.diag.setObjectName("muted")
        self.body.addWidget(self.diag)
        self.which = QComboBox()
        self.which.addItems([ESTIMATED, PAIRWISE])
        self.which.currentIndexChanged.connect(self.draw)
        self.body.addWidget(hrow(QLabel("Matrice affichée"), self.which, stretch_last=False))
        self.heat = charts.ChartCanvas(560)
        self.body.addWidget(ChartCard("Matrice de corrélation", self.heat,
                                      "Bleu : les titres évoluent ensemble ; rouge : en sens "
                                      "inverse ; gris : données communes insuffisantes."))
        self.body.addWidget(section("Paires les plus et les moins corrélées"))
        self.pairs = DataTable(["Titre 1", "Titre 2", "Corrélation", "Dates communes"])
        self.pairs.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.pairs.setMinimumHeight(260)
        self.body.addWidget(self.pairs)
        self.body.addWidget(section("Matrice de variance-covariance annualisée"))
        self.cov = DataTable(["—"])
        self.cov.setMinimumHeight(260)
        self.body.addWidget(self.cov)
        self.heat.empty("Lancez l'analyse pour afficher la matrice.")

    def show_error(self, msg: str) -> None:
        QMessageBox.warning(self, "Analyse impossible", msg)

    def show_outcome(self, out: AnalysisOutcome) -> None:
        self.outcome = out
        est = out.covariance
        self.k_assets.set(str(len(out.result.metrics)))
        if est is None:
            for k in (self.k_obs, self.k_cond, self.k_shrink):
                k.set("—")
            self.diag.setText(f"Covariance non estimée : {out.covariance_error}")
            self.cov.setColumnCount(1)
            self.cov.setHorizontalHeaderLabels(["—"])
            self.cov.fill([])
        else:
            self.k_obs.set(f"{est.n_obs}", f"{est.start:%d/%m/%Y} → {est.end:%d/%m/%Y}")
            self.k_cond.set(f"{est.condition_number:.3g}".replace(".", ","),
                                  "bien conditionnée" if est.well_conditioned
                                  else "à ne pas optimiser")
            self.k_shrink.set("—" if est.shrinkage is None
                                    else f"{est.shrinkage:.1%}".replace(".", ","),
                                    est.method.value)
            msgs = est.warnings or ["Matrice semi-définie positive et bien conditionnée."]
            self.diag.setText("\n".join(f"• {m}" for m in msgs))
            cols = list(est.annual.columns)
            self.cov.setColumnCount(len(cols) + 1)
            self.cov.setHorizontalHeaderLabels(["", *cols])
            self.cov.formats = {j: _cov_fmt for j in range(1, len(cols) + 1)}
            # Peu de titres : colonnes réparties sur la largeur ; sinon défilement horizontal.
            self.cov.horizontalHeader().setSectionResizeMode(
                QHeaderView.ResizeMode.Stretch if len(cols) <= 12
                else QHeaderView.ResizeMode.ResizeToContents)
            a = est.annual.to_numpy(dtype=float)
            self.cov.fill([[str(c), *[round(float(v), 5) for v in a[i]]]
                           for i, c in enumerate(cols)])
        self.draw()

    def draw(self) -> None:
        out = self.outcome
        if out is None:
            return
        if self.which.currentText() == ESTIMATED and out.covariance is not None:
            corr = out.covariance.correlation
            common = pd.DataFrame(out.covariance.n_obs, index=corr.index, columns=corr.columns)
        else:
            corr, common = out.pairwise_corr, out.common_obs
        charts.draw_heatmap(self.heat, corr)
        rows = top_pairs(corr, common)
        self.pairs.fill(rows, {(i, 2): theme.change_color(float(str(r[2])))
                               for i, r in enumerate(rows)})
