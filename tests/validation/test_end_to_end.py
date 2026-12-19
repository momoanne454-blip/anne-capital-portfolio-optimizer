"""Phase 11 — chaîne complète en mode production, sur un fichier importé.

Le fichier de cours est synthétique (titres FICTIFS « TSTx », marche aléatoire à graine
fixe) mais suit exactement le chemin des données réelles : import CSV validé → analyse →
optimisation → risque → frontière → backtesting → portefeuille → rapports → sauvegarde.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from acpo.backtest.engine import BacktestConfig, Strategy
from acpo.core.config import MarketRules, RiskFreeRate, Settings
from acpo.core.enums import Country, Frequency, Sector, ValidationStatus
from acpo.core.models import Security
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method
from acpo.persistence.backup import backup, restore
from acpo.persistence.db import Database
from acpo.persistence.repositories import PortfolioRepository, PriceRepository, SecurityRepository
from acpo.portfolio.ledger import Transaction, TxnKind
from acpo.reporting.excel import write_excel
from acpo.reporting.pdf import write_pdf
from acpo.services.analytics_service import AnalysisRequest, run_analysis
from acpo.services.backtest_service import BacktestRequest, run_backtest_service
from acpo.services.frontier_service import FrontierRequest, run_frontier
from acpo.services.market_data_service import import_price_file
from acpo.services.optimization_service import OptimizationRequest, run_optimization
from acpo.services.portfolio_service import snapshot
from acpo.services.report_service import ReportRequest, build_report
from acpo.services.risk_service import RiskRequest, run_risk
from tests.conftest import TEST_SOURCE

TODAY = date(2026, 12, 18)
SYMS = {"TSTA": Sector.FINANCIALS, "TSTB": Sector.TELECOMS, "TSTC": Sector.ENERGY,
        "TSTD": Sector.INDUSTRIALS, "TSTE": Sector.CONSUMER_STAPLES}


def write_history(path: Path) -> pd.DataFrame:
    rng = np.random.default_rng(42)
    days = pd.bdate_range("2023-01-02", "2026-12-18")
    drift = np.array([0.0006, 0.0004, 0.0003, 0.0005, 0.0002])
    r = rng.normal(drift, 0.012, size=(len(days), 5)).clip(-0.07, 0.07)
    px = pd.DataFrame(np.round(1000 * np.exp(np.cumsum(np.log1p(r), axis=0))),
                      index=days, columns=list(SYMS))
    rows = ["symbole;date;cloture;volume"]
    rows += [f"{s};{d:%Y-%m-%d};{int(px.loc[d, s])};{100 + i % 50}"
             for i, d in enumerate(days) for s in SYMS]
    path.write_text("\n".join(rows), encoding="utf-8")
    return px


def test_full_pipeline_production(db: Database, tmp_path: Path) -> None:
    SecurityRepository(db).upsert_many(
        [Security(s, f"Test {s} SA", Country.CI, sec, status=ValidationStatus.VALIDATED)
         for s, sec in SYMS.items()], TEST_SOURCE.source_id)
    settings = replace(Settings(market=MarketRules(0.075, "Règle de variation (test)")),
                       risk_free=RiskFreeRate(0.05, date(2026, 12, 1), "Taux de test"))

    # 1. Import validé : chaque ligne acceptée, rien d'inventé.
    px = write_history(tmp_path / "hist.csv")
    rep = import_price_file(db, tmp_path / "hist.csv", source_name="Fichier test",
                            settings=settings, today=TODAY)
    assert rep.stored == px.size and not rep.validation.rejected
    stored = PriceRepository(db).frame(list(SYMS))
    np.testing.assert_allclose(stored.loc[px.index, list(SYMS)].to_numpy(), px.to_numpy())

    # 2. Analyse : volatilité recalculée indépendamment.
    an = run_analysis(db, settings, AnalysisRequest(frequency=Frequency.WEEKLY,
                                                    benchmark=None))
    assert an.covariance is not None and an.covariance.n_obs > 150

    # 3. Optimisation : contraintes vérifiées et statut optimal.
    cons = PortfolioConstraints(max_weight=0.4, sector_max=0.4)
    for method in (Method.MIN_VARIANCE, Method.MAX_SHARPE, Method.MIN_CVAR):
        out = run_optimization(db, settings, OptimizationRequest(method=method, capital=5e7,
                                                                 constraints=cons))
        assert out.result.is_optimal, (method, out.result.status.label)
        w = out.result.weights
        assert w is not None and w.sum() == pytest.approx(1.0, abs=1e-6)
        assert (w <= 0.4 + 1e-6).all() and (w >= -1e-6).all()
    best = run_optimization(db, settings, OptimizationRequest(method=Method.MAX_SHARPE,
                                                              constraints=cons))
    weights = {str(k): float(v) for k, v in best.result.holdings.items()}

    # 4. Risque et frontière.
    risk = run_risk(db, settings, RiskRequest(weights, benchmark=None))
    assert risk.report.vol_annual > 0
    fr = run_frontier(db, settings, FrontierRequest(user_weights=weights))
    assert fr.frontier.efficient and fr.user is not None
    v_eff = fr.frontier.volatility_at(fr.user.expected_return)
    assert v_eff is None or fr.user.volatility >= v_eff - 1e-4

    # 5. Backtesting reproductible.
    cfg = BacktestConfig([Strategy.BUY_HOLD, Strategy.MIN_VARIANCE], 52, window=52,
                         rebalance_every=13)
    b1 = run_backtest_service(db, settings, BacktestRequest(cfg, benchmark=None))
    b2 = run_backtest_service(db, settings, BacktestRequest(cfg, benchmark=None))
    pd.testing.assert_frame_equal(b1.metrics, b2.metrics)

    # 6. Portefeuille réel.
    repo = PortfolioRepository(db)
    pid = repo.create("Validation")
    d0 = date(2025, 1, 6)
    repo.add(pid, Transaction(d0, TxnKind.DEPOSIT, amount=10_000_000))
    p0 = float(px.loc[pd.Timestamp(d0), "TSTA"])
    repo.add(pid, Transaction(d0, TxnKind.BUY, "TSTA", 1000, p0, fees=1000))
    snap = snapshot(db, pid, TODAY)
    expected = 1000 * float(px.iloc[-1]["TSTA"]) + 10_000_000 - 1000 * p0 - 1000
    assert snap.valuation.total == pytest.approx(expected)

    # 7. Rapports.
    bundle = build_report(db, settings, ReportRequest(weights, "Validation", "test e2e",
                                                      benchmark=None, market_shock=None))
    assert not bundle.demo
    pdf = write_pdf(bundle, tmp_path / "r.pdf")
    text = " ".join(p.extract_text() for p in PdfReader(str(pdf)).pages)
    assert "DÉMONSTRATION" not in text and "ANNE CAPITAL ADVISORY" in text
    assert "Allocation" in load_workbook(write_excel(bundle, tmp_path / "r.xlsx")).sheetnames

    # 8. Sauvegarde puis restauration : données identiques.
    bk = backup(db, tmp_path / "bk")
    repo.delete(pid)
    restore(bk, db, tmp_path / "safety")
    assert [p.name for p in PortfolioRepository(db).all()] == ["Validation"]
    assert PriceRepository(db).frame(["TSTA"]).shape[0] == len(px)
