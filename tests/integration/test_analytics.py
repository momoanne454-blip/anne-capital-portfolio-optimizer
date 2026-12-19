"""Phase 4 — chaîne complète : base SQLite → service d'analyse → vues."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from acpo.core.config import RiskFreeRate, Settings
from acpo.core.enums import Frequency, ValidationStatus
from acpo.core.errors import ACPOError
from acpo.core.models import PriceObservation
from acpo.persistence.db import Database
from acpo.persistence.repositories import IndexRepository, PriceRepository
from acpo.quant.covariance import CovarianceMethod
from acpo.services.analytics_service import AnalysisRequest, run_analysis, usable_risk_free

# Séries SYNTHÉTIQUES (tests) : symboles fictifs TSTA, TSTB.


def _fill(db: Database, n_days: int = 700, seed: int = 5) -> pd.DatetimeIndex:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=n_days)
    m = rng.normal(0.0003, 0.01, n_days)
    series = {"TSTA": 1000 * np.exp(np.cumsum(0.8 * m + rng.normal(0, 0.008, n_days))),
              "TSTB": 2500 * np.exp(np.cumsum(1.2 * m + rng.normal(0, 0.01, n_days)))}
    obs = []
    for sym, px in series.items():
        for i, (d, p) in enumerate(zip(idx, px, strict=True)):
            st = ValidationStatus.ESTIMATED if (sym == "TSTB" and i == 10) else \
                ValidationStatus.VALIDATED
            obs.append(PriceObservation(sym, d.date(), round(float(p), 2), "test", st))
    obs.append(PriceObservation("TSTA", idx[-1].date() + pd.Timedelta(days=3), 1.0, "test",
                                ValidationStatus.RAW))  # non utilisable : doit être ignoré
    PriceRepository(db).upsert_many(obs)
    idx_vals = 200 * np.exp(np.cumsum(m))
    IndexRepository(db).upsert_values("BRVM-C", [(d.date(), float(v), "test",
                                                  ValidationStatus.VALIDATED)
                                                 for d, v in zip(idx, idx_vals, strict=True)])
    return idx


def test_run_analysis_end_to_end(db_with_securities: Database) -> None:
    _fill(db_with_securities)
    s = Settings(risk_free=RiskFreeRate(0.035, date(2026, 12, 1), "Test : taux fictif"))
    out = run_analysis(db_with_securities, s, AnalysisRequest(frequency=Frequency.WEEKLY))
    assert set(out.result.metrics) == {"TSTA", "TSTB"}
    a = out.result.metrics["TSTA"]
    assert a.sharpe is not None and a.beta is not None and a.alpha_annual is not None
    assert 0.5 < a.beta < 1.1 and out.result.metrics["TSTB"].beta > a.beta  # type: ignore[operator]
    assert out.covariance is not None and out.covariance.well_conditioned
    assert out.covariance.method is CovarianceMethod.LEDOIT_WOLF
    assert out.rf_source and "Test" in out.rf_source
    assert any("estimé" in w for w in out.warnings)
    # Le cours « brut » ajouté après la dernière séance n'est pas utilisé.
    assert a.end <= pd.Timestamp("2025-09-30")


def test_undocumented_rate_is_ignored() -> None:
    rf, src, warns = usable_risk_free(Settings(risk_free=RiskFreeRate(0.03)))
    assert rf is None and src is None and warns
    assert usable_risk_free(Settings())[0] is None


def test_no_prices_explains(db_with_securities: Database) -> None:
    with pytest.raises(ACPOError, match="Données de marché"):
        run_analysis(db_with_securities, Settings(), AnalysisRequest())


def test_short_benchmark_is_reported(db_with_securities: Database) -> None:
    _fill(db_with_securities)
    out = run_analysis(db_with_securities, Settings(),
                       AnalysisRequest(benchmark="BRVM-30"))
    assert out.result.metrics["TSTA"].beta is None
    assert any("BRVM-30" in w for w in out.warnings)


@pytest.mark.gui
def test_analysis_views(qtbot, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    from acpo.core.paths import AppPaths
    from acpo.services.app_context import AppContext
    from acpo.ui.views.analysis import AnalysisView
    from acpo.ui.views.correlation import CorrelationView

    ctx = AppContext.create(AppPaths(tmp_path / "home"))
    from acpo.persistence.repositories import SecurityRepository, SourceRepository
    from tests.conftest import TEST_SOURCE

    SourceRepository(ctx.db).upsert(TEST_SOURCE)
    from acpo.core.enums import Country, Sector
    from acpo.core.models import Security

    SecurityRepository(ctx.db).upsert_many(
        [Security("TSTA", "Test Alpha SA", Country.CI, Sector.FINANCIALS,
                  status=ValidationStatus.VALIDATED),
         Security("TSTB", "Test Beta SA", Country.SN, Sector.TELECOMS,
                  status=ValidationStatus.VALIDATED)], TEST_SOURCE.source_id)
    _fill(ctx.db)
    view = AnalysisView(ctx)
    qtbot.addWidget(view)
    view.refresh()
    assert "2 titres" in view.status.text()
    view.controls.freq.setCurrentIndex(1)
    req = view.controls.request()
    assert req.frequency is Frequency.MONTHLY and req.benchmark == "BRVM-C"
    assert view.controls.request().cov_method is CovarianceMethod.LEDOIT_WOLF
    view.controls.freq.setCurrentIndex(0)
    out = run_analysis(ctx.db, ctx.settings, view.controls.request())
    view.show_outcome(out)
    assert view.table.rowCount() == 2
    assert view.interp.rowCount() > 8
    assert "TSTA" in view.detail_title.text() or "TSTB" in view.detail_title.text()
    cv = CorrelationView(ctx)
    qtbot.addWidget(cv)
    cv.show_outcome(out)
    assert cv.pairs.rowCount() == 1 and cv.cov.rowCount() == 2
    cv.which.setCurrentIndex(1)
    ctx.close()


def test_demo_data_only_in_demo_database(tmp_path: Path, db: Database) -> None:
    from acpo.core.enums import DataMode
    from acpo.services.demo_data import generate_demo_data

    with pytest.raises(ACPOError):
        generate_demo_data(db, end=date(2026, 12, 18))
    demo = Database.open(tmp_path / "demo.sqlite", DataMode.DEMO)
    n = generate_demo_data(demo, end=date(2026, 12, 18))
    assert n == 8 * 750
    out = run_analysis(demo, Settings(), AnalysisRequest())
    assert len(out.result.metrics) == 8
    assert all(s.startswith("DM") for s in out.result.metrics)
    daily = run_analysis(demo, Settings(), AnalysisRequest(frequency=Frequency.DAILY))
    assert daily.result.metrics["DMASS"].zero_return_share > 0.5
    assert daily.result.annualization.periods_per_year > 200
    assert out.covariance is not None and out.covariance.well_conditioned
    demo.close()


def test_worker_db_uses_open_database_mode(tmp_path: Path) -> None:
    """Changement de mode en attente de redémarrage : les calculs restent sur la base ouverte."""
    from dataclasses import replace as dc_replace

    from acpo.core.enums import DataMode
    from acpo.core.paths import AppPaths
    from acpo.services.app_context import AppContext

    ctx = AppContext.create(AppPaths(tmp_path / "home"))
    ctx.save_settings(dc_replace(ctx.settings, data_mode=DataMode.DEMO))
    with ctx.open_worker_db() as wdb:
        assert wdb.mode is DataMode.PRODUCTION
    ctx.close()
