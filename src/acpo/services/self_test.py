"""Autotest intégré : ``acpo --self-test``.

Exécute toute la chaîne de calcul dans un répertoire temporaire, sur le jeu de
DÉMONSTRATION (données fictives), et contrôle chaque résultat par une vérification
indépendante. Sert à valider une installation, en particulier l'exécutable Windows
(solveurs, polices, ReportLab, OpenPyXL embarqués). Aucune donnée de l'utilisateur
n'est lue ni modifiée.
"""

from __future__ import annotations

import itertools
import tempfile
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

import numpy as np

from acpo import __version__

DEMO_END = date(2026, 12, 18)


@dataclass
class SelfTestReport:
    results: list[tuple[str, bool, str, float]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.results) and all(r[1] for r in self.results)

    def format(self) -> str:
        lines = [f"ACPO {__version__} — autotest (données de DÉMONSTRATION fictives)", ""]
        for name, ok, detail, secs in self.results:
            lines.append(f"[{'OK   ' if ok else 'ÉCHEC'}] {name} ({secs:.1f} s)"
                         + (f" — {detail}" if detail else ""))
        n_ok = sum(1 for r in self.results if r[1])
        lines += ["", f"{n_ok}/{len(self.results)} contrôles réussis."]
        return "\n".join(lines)


def run_self_test(workdir: Path | None = None) -> SelfTestReport:
    from acpo.backtest.engine import BacktestConfig, Strategy
    from acpo.core.config import RiskFreeRate, Settings, TransactionCosts
    from acpo.core.enums import DataMode
    from acpo.optim.constraints import PortfolioConstraints
    from acpo.optim.engine import Method, OptimizationInput, optimize
    from acpo.persistence.backup import backup
    from acpo.persistence.db import Database
    from acpo.risk.montecarlo import MCConfig
    from acpo.services.backtest_service import BacktestRequest, run_backtest_service
    from acpo.services.demo_data import generate_demo_data
    from acpo.services.frontier_service import FrontierRequest, run_frontier
    from acpo.services.optimization_service import OptimizationRequest, run_optimization
    from acpo.services.report_service import ReportRequest, build_report
    from acpo.services.risk_service import run_montecarlo

    rep = SelfTestReport()
    tmp = tempfile.TemporaryDirectory(prefix="acpo_selftest_")
    root = workdir or Path(tmp.name)
    root.mkdir(parents=True, exist_ok=True)
    state: dict[str, object] = {}

    def check(name: str, fn: Callable[[], str]) -> None:
        t0 = time.perf_counter()
        try:
            detail = fn()
            rep.results.append((name, True, detail, time.perf_counter() - t0))
        except Exception as exc:
            tb = traceback.format_exc(limit=2).strip().splitlines()[-1]
            rep.results.append((name, False, f"{exc} [{tb}]", time.perf_counter() - t0))

    settings = replace(Settings(), data_mode=DataMode.DEMO,
                       risk_free=RiskFreeRate(0.045, DEMO_END, "Taux FICTIF — autotest"),
                       costs=TransactionCosts(brokerage_rate=0.006, exchange_fee_rate=0.001,
                                              tax_rate=0.18, source="Barème FICTIF"))

    def solvers() -> str:
        import cvxpy as cp

        have = set(cp.installed_solvers())  # type: ignore[no-untyped-call]
        need = {"CLARABEL", "HIGHS", "SCIP"}
        missing = need - have
        if missing:
            raise RuntimeError(f"solveurs absents : {', '.join(sorted(missing))}")
        return ", ".join(sorted(have))

    def closed_form() -> str:
        syms = ["A", "B", "C"]
        import pandas as pd

        cov = pd.DataFrame([[0.04, 0.006, 0.01], [0.006, 0.09, 0.012], [0.01, 0.012, 0.0625]],
                           index=syms, columns=syms)
        mu = pd.Series([0.08, 0.12, 0.10], index=syms)
        res = optimize(OptimizationInput(mu, cov, 52, 0.03), Method.MIN_VARIANCE,
                       PortfolioConstraints(long_only=False, max_weight=1.0,
                                            allow_leverage=True, max_gross_exposure=10))
        inv = np.linalg.inv(cov.to_numpy())
        ref = inv @ np.ones(3) / (np.ones(3) @ inv @ np.ones(3))
        assert res.weights is not None
        err = float(np.abs(res.weights.to_numpy() - ref).max())
        if not res.is_optimal or err > 1e-5:
            raise AssertionError(f"écart à la formule fermée {err:.2e}")
        return f"écart max {err:.1e}"

    def demo_db() -> str:
        db = Database.open(root / "selftest_DEMO.sqlite", DataMode.DEMO)
        generate_demo_data(db, end=DEMO_END)
        state["db"] = db
        return "base de démonstration créée"

    def optimisation() -> str:
        db = state["db"]
        assert isinstance(db, Database)
        cons = PortfolioConstraints(max_weight=0.35)
        out = []
        for m in (Method.MIN_VARIANCE, Method.MAX_SHARPE, Method.MIN_CVAR):
            r = run_optimization(db, settings, OptimizationRequest(method=m, constraints=cons))
            w = r.result.weights
            if not r.result.is_optimal or w is None:
                raise AssertionError(f"{m.value} : {r.result.status.label}")
            if abs(float(w.sum()) - 1) > 1e-6 or float(w.max()) > 0.35 + 1e-6:
                raise AssertionError(f"{m.value} : contraintes non respectées")
            out.append(m.value)
            if m is Method.MAX_SHARPE:
                state["weights"] = {str(k): float(v) for k, v in r.result.holdings.items()}
        return ", ".join(out)

    def frontier() -> str:
        db = state["db"]
        assert isinstance(db, Database)
        fr = run_frontier(db, settings, FrontierRequest())
        eff = fr.frontier.efficient
        if len(eff) < 5:
            raise AssertionError(f"{len(eff)} points efficients seulement")
        vols = [float(p.volatility or 0.0) for p in eff]
        if any(b < a - 1e-6 for a, b in itertools.pairwise(vols)):
            raise AssertionError("volatilité non croissante le long de la frontière")
        return f"{len(eff)} points vérifiés"

    def montecarlo() -> str:
        db = state["db"]
        w = state["weights"]
        assert isinstance(db, Database) and isinstance(w, dict)
        cfg = MCConfig(horizon=13, n_paths=2000, seed=7)
        a = run_montecarlo(db, settings, w, cfg)
        b = run_montecarlo(db, settings, w, cfg)
        if not np.array_equal(a.terminal, b.terminal):
            raise AssertionError("simulation non reproductible à graine égale")
        return "2 000 trajectoires, reproductibles"

    def backtest() -> str:
        db = state["db"]
        assert isinstance(db, Database)
        cfg = BacktestConfig([Strategy.EQUAL_WEIGHT, Strategy.MIN_VARIANCE], 52, window=52,
                             rebalance_every=13)
        r1 = run_backtest_service(db, settings, BacktestRequest(cfg))
        r2 = run_backtest_service(db, settings, BacktestRequest(cfg))
        if not r1.metrics.equals(r2.metrics):
            raise AssertionError("backtest non reproductible")
        return f"{len(r1.metrics)} lignes de résultats identiques sur deux exécutions"

    def reports() -> str:
        from acpo.reporting.excel import write_excel
        from acpo.reporting.pdf import write_pdf

        db = state["db"]
        w = state["weights"]
        assert isinstance(db, Database) and isinstance(w, dict)
        b = build_report(db, settings, ReportRequest(w, "Autotest", "autotest"))
        pdf = write_pdf(b, root / "autotest_DEMO.pdf")
        xls = write_excel(b, root / "autotest_DEMO.xlsx")
        if pdf.read_bytes()[:5] != b"%PDF-" or pdf.stat().st_size < 50_000:
            raise AssertionError("PDF invalide")
        if xls.read_bytes()[:2] != b"PK":
            raise AssertionError("classeur Excel invalide")
        return f"PDF {pdf.stat().st_size // 1024} Ko, Excel {xls.stat().st_size // 1024} Ko"

    def save() -> str:
        db = state["db"]
        assert isinstance(db, Database)
        p = backup(db, root / "backups", keep=2)
        return f"sauvegarde vérifiée ({p.stat().st_size // 1024} Ko)"

    check("Solveurs d'optimisation", solvers)
    check("Variance minimale = formule fermée", closed_form)
    check("Données de démonstration", demo_db)
    if "db" in state:
        check("Optimisations sous contraintes", optimisation)
        check("Frontière efficiente", frontier)
        if "weights" in state:
            check("Monte Carlo", montecarlo)
            check("Rapports PDF et Excel", reports)
        check("Backtesting reproductible", backtest)
        check("Sauvegarde de la base", save)
        db = state["db"]
        if isinstance(db, Database):
            db.close()
    if workdir is None:
        tmp.cleanup()
    return rep
