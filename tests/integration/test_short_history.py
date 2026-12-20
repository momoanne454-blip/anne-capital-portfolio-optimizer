"""Historique trop court : jamais de plantage, une explication claire.

Cas réel : après une synchronisation brvm.org, la base ne contient que la
dernière séance publiée (une seule observation par titre).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from acpo.core.config import Settings
from acpo.core.enums import Frequency, ValidationStatus
from acpo.core.errors import ACPOError
from acpo.core.models import PriceObservation
from acpo.persistence.db import Database
from acpo.persistence.repositories import PriceRepository
from acpo.services.analytics_service import AnalysisRequest, run_analysis

LAST = pd.Timestamp("2026-12-18")


def _prices(db: Database, history: dict[str, int]) -> None:
    rng = np.random.default_rng(3)
    obs = []
    for sym, n in history.items():
        idx = pd.bdate_range(end=LAST, periods=n)
        px = 1000 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
        obs += [PriceObservation(sym, d.date(), round(float(p), 2), "test",
                                 ValidationStatus.VALIDATED) for d, p in zip(idx, px, strict=True)]
    PriceRepository(db).upsert_many(obs)


@pytest.mark.parametrize("freq", list(Frequency))
@pytest.mark.parametrize("history", [
    {"TSTA": 1, "TSTB": 1},            # synchronisation seule : une séance
    {"TSTA": 2, "TSTB": 1},
    {"TSTA": 400, "TSTB": 1},          # un titre profond, un titre à une séance
    {"TSTA": 400, "TSTB": 3},
])
def test_short_history_never_crashes(db_with_securities: Database, freq: Frequency,
                                     history: dict[str, int]) -> None:
    _prices(db_with_securities, history)
    try:
        out = run_analysis(db_with_securities, Settings(), AnalysisRequest(frequency=freq))
    except ACPOError as exc:          # refus expliqué : acceptable
        assert str(exc)
        return
    res = out.result
    assert set(res.metrics) | set(res.excluded) <= set(history)
    for sym, n in history.items():
        if n < 10:
            assert res.excluded.get(sym)


SERVICES = ["optimisation", "risque", "frontiere", "montecarlo", "backtest"]


@pytest.mark.parametrize("service", SERVICES)
@pytest.mark.parametrize("history", [{"TSTA": 1, "TSTB": 1}, {"TSTA": 3, "TSTB": 2},
                                     {"TSTA": 400, "TSTB": 1}])
def test_other_services_refuse_cleanly(db_with_securities: Database, service: str,
                                       history: dict[str, int]) -> None:
    """Optimisation, risque, frontière, Monte Carlo, backtest : refus expliqué, pas de plantage."""
    from acpo.backtest.engine import BacktestConfig, Strategy
    from acpo.risk.montecarlo import MCConfig
    from acpo.services.backtest_service import BacktestRequest, run_backtest_service
    from acpo.services.frontier_service import FrontierRequest, run_frontier
    from acpo.services.optimization_service import OptimizationRequest, run_optimization
    from acpo.services.risk_service import RiskRequest, run_montecarlo, run_risk

    _prices(db_with_securities, history)
    s = Settings()
    w = {"TSTA": 0.5, "TSTB": 0.5}
    bt = BacktestConfig([Strategy.BUY_HOLD, Strategy.MIN_VARIANCE], 52)
    calls = {
        "optimisation": lambda: run_optimization(db_with_securities, s, OptimizationRequest()),
        "risque": lambda: run_risk(db_with_securities, s, RiskRequest(w)),
        "frontiere": lambda: run_frontier(db_with_securities, s, FrontierRequest(n_points=5)),
        "montecarlo": lambda: run_montecarlo(db_with_securities, s, w, MCConfig(n_paths=200)),
        "backtest": lambda: run_backtest_service(db_with_securities, s, BacktestRequest(bt)),
    }
    try:
        calls[service]()
    except ACPOError as exc:
        assert str(exc)
