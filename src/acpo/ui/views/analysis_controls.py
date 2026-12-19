"""Barre de paramètres commune aux vues d'analyse (fréquence, indice, estimateur)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtWidgets import QComboBox, QLabel, QPushButton, QWidget

from acpo.core.enums import Frequency
from acpo.quant.covariance import CovarianceMethod
from acpo.services.analytics_service import AnalysisOutcome, AnalysisRequest, run_analysis
from acpo.services.app_context import AppContext
from acpo.ui.widgets.common import hrow
from acpo.ui.workers import run_task


class AnalysisControls:
    def __init__(self, ctx: AppContext, on_done: Callable[[AnalysisOutcome], None],
                 on_error: Callable[[str], None], *, with_benchmark: bool = True,
                 with_cov: bool = False) -> None:
        self.ctx = ctx
        self._done, self._error = on_done, on_error
        self.freq = QComboBox()
        for f in (Frequency.WEEKLY, Frequency.MONTHLY, Frequency.DAILY):
            self.freq.addItem(f.label, f)
        self.freq.setToolTip("Hebdomadaire conseillé à la BRVM : atténue l'effet des cours "
                             "figés des titres peu échangés.")
        self.bench = QComboBox()
        self.bench.addItem("Aucun indice", None)
        for code, name, _ in ctx_indices(ctx):
            self.bench.addItem(f"{name} ({code})", code)
        composite = self.bench.findData("BRVM-C")
        self.bench.setCurrentIndex(composite if composite >= 0 else 0)
        self.cov = QComboBox()
        for m in CovarianceMethod:
            self.cov.addItem(m.value, m)
        self.cov.setCurrentIndex(1)
        self.run = QPushButton("Lancer l'analyse")
        self.run.setObjectName("primary")
        self.run.clicked.connect(self.start)
        widgets: list[QWidget] = [QLabel("Fréquence"), self.freq]
        if with_benchmark:
            widgets += [QLabel("Indice de référence"), self.bench]
        if with_cov:
            widgets += [QLabel("Estimateur de covariance"), self.cov]
        self.widget = hrow(*widgets, self.run)

    def request(self) -> AnalysisRequest:
        # Qt convertit les StrEnum en simples chaînes : on reconstruit les énumérations.
        bench = self.bench.currentData()
        return AnalysisRequest(frequency=Frequency(self.freq.currentData()),
                               benchmark=str(bench) if bench else None,
                               cov_method=CovarianceMethod(self.cov.currentData()))

    def start(self) -> None:
        req = self.request()
        ctx = self.ctx
        self.run.setEnabled(False)
        self.run.setText("Calcul en cours…")

        def job() -> AnalysisOutcome:
            with ctx.open_worker_db() as wdb:
                return run_analysis(wdb, ctx.settings, req)

        run_task(job, self._ok, self._ko)

    def _reset(self) -> None:
        self.run.setEnabled(True)
        self.run.setText("Lancer l'analyse")

    def _ok(self, out: AnalysisOutcome) -> None:
        self._reset()
        self._done(out)

    def _ko(self, msg: str) -> None:
        self._reset()
        self._error(msg)


def ctx_indices(ctx: AppContext) -> list[tuple[str, str, str]]:
    from acpo.persistence.repositories import IndexRepository

    return IndexRepository(ctx.db).list_indices()
