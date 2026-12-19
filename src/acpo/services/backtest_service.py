"""Backtesting sur les cours de la base (référentiel, indice et barème de coûts compris)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

import pandas as pd

from acpo.backtest.engine import BacktestConfig, BacktestResult, Strategy, performance, run_backtest
from acpo.core.config import Settings
from acpo.core.enums import Frequency
from acpo.core.errors import ACPOError
from acpo.data.frequency import resample_prices
from acpo.persistence.db import Database
from acpo.persistence.repositories import IndexRepository, PriceRepository, SecurityRepository
from acpo.quant.returns import annualization_for
from acpo.services.analytics_service import symbols_with_prices, usable_risk_free


@dataclass(frozen=True, slots=True)
class BacktestRequest:
    config: BacktestConfig
    frequency: Frequency = Frequency.WEEKLY
    symbols: Sequence[str] | None = None
    benchmark: str | None = "BRVM-C"
    apply_costs: bool = True


@dataclass(slots=True)
class BacktestOutcome:
    request: BacktestRequest
    result: BacktestResult
    metrics: pd.DataFrame              # une ligne par stratégie (+ indice)
    warnings: list[str] = field(default_factory=list)


def listing_mask(db: Database, symbols: Sequence[str], dates: pd.Index) -> pd.DataFrame:
    secs = {s.symbol: s for s in SecurityRepository(db).find(include_rejected=True)}
    out = pd.DataFrame(True, index=dates, columns=list(symbols))
    for s in symbols:
        sec = secs.get(s)
        if sec is not None:
            out[s] = [sec.is_listed_on(pd.Timestamp(d).date()) for d in dates]
    return out


def run_backtest_service(db: Database, settings: Settings, req: BacktestRequest
                         ) -> BacktestOutcome:
    syms = list(req.symbols or [s for s, _ in symbols_with_prices(db)])
    if len(syms) < 2:
        raise ACPOError("Au moins deux titres avec historique sont nécessaires au backtesting.")
    daily = PriceRepository(db).frame(syms).dropna(how="all")
    if daily.empty:
        raise ACPOError("Aucun cours utilisable : importez des historiques.")
    daily.index = pd.to_datetime(daily.index)
    ann = annualization_for(req.frequency, daily)
    prices = resample_prices(daily, req.frequency).prices.dropna(how="all")
    warns: list[str] = []
    rf, _src, rf_warn = usable_risk_free(settings)
    warns += rf_warn
    cost = settings.costs.total_rate() if req.apply_costs and settings.costs.is_set else None
    if req.apply_costs and not settings.costs.is_set:
        warns.append("Barème de coûts non renseigné (Paramètres) : résultats bruts de frais.")
    cfg = replace(req.config, periods_per_year=ann.periods_per_year, rf=rf, cost_rate=cost)
    bench_series = None
    if req.benchmark:
        b = IndexRepository(db).series(req.benchmark)
        if len(b):
            b.index = pd.to_datetime(b.index)
            bench_series = resample_prices(b.to_frame("b"), req.frequency).prices["b"].dropna()
        else:
            warns.append(f"Aucun historique pour l'indice {req.benchmark}.")
    res = run_backtest(prices, cfg, listed=listing_mask(db, syms, prices.index),
                       benchmark=bench_series)
    rows = {}
    for r in res.results:
        m = performance(r.equity, cfg.periods_per_year, rf, res.benchmark)
        m.update({"rotation_moyenne": float(r.turnover.mean()) if len(r.turnover) else 0.0,
                  "couts": r.costs, "reequilibrages": float(r.rebalances),
                  "non_effectues": float(r.skipped), "valeur_finale": float(r.equity.iloc[-1])})
        rows[r.strategy.value] = m
    if res.benchmark is not None:
        m = performance(res.benchmark, cfg.periods_per_year, rf)
        m["valeur_finale"] = float(res.benchmark.iloc[-1])
        rows[f"Indice {req.benchmark}"] = m
    for s, why in res.excluded.items():
        warns.append(f"« {s.value} » non testée : {why}.")
    return BacktestOutcome(req, res, pd.DataFrame(rows).T, warns)


__all__ = ["BacktestOutcome", "BacktestRequest", "Strategy", "run_backtest_service"]
