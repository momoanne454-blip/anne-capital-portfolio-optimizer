"""Analyse quantitative à partir de la base : sélection des données, calculs, traçabilité.

Le service ne lit que les cours **utilisables** (validés, corrigés, estimés) ;
la part de valeurs estimées est rapportée pour chaque titre. Le taux sans
risque n'est utilisé que s'il est renseigné, daté et sourcé.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from acpo.core.config import Settings
from acpo.core.enums import Frequency
from acpo.core.errors import ACPOError
from acpo.persistence.db import Database
from acpo.persistence.repositories import IndexRepository, PriceRepository
from acpo.quant.analysis import AnalysisResult, analyze_assets
from acpo.quant.covariance import (
    CovarianceEstimate,
    CovarianceMethod,
    estimate_covariance,
    pairwise_correlation,
)


@dataclass(frozen=True, slots=True)
class AnalysisRequest:
    symbols: list[str] | None = None      # None : tous les titres ayant des cours
    frequency: Frequency = Frequency.WEEKLY
    start: date | None = None
    end: date | None = None
    benchmark: str | None = "BRVM-C"
    cov_method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF


@dataclass(slots=True)
class AnalysisOutcome:
    request: AnalysisRequest
    result: AnalysisResult
    covariance: CovarianceEstimate | None
    covariance_error: str | None
    pairwise_corr: pd.DataFrame
    common_obs: pd.DataFrame
    estimated_share: dict[str, float]
    rf_source: str | None
    warnings: list[str] = field(default_factory=list)


def symbols_with_prices(db: Database) -> list[tuple[str, int]]:
    rows = db.conn.execute(
        "SELECT symbol, COUNT(*) FROM price_obs WHERE status IN ('valide','corrige','estime') "
        "GROUP BY symbol ORDER BY symbol").fetchall()
    return [(str(r[0]), int(r[1])) for r in rows]


def usable_risk_free(settings: Settings) -> tuple[float | None, str | None, list[str]]:
    rf = settings.risk_free
    if rf.annual_rate is None:
        return None, None, []
    problems = rf.issues()
    if problems:
        return None, None, [f"Taux sans risque ignoré : {p}" for p in problems]
    return rf.annual_rate, f"{rf.source} ({rf.as_of:%d/%m/%Y})" if rf.as_of else rf.source, []


def run_analysis(db: Database, settings: Settings, req: AnalysisRequest) -> AnalysisOutcome:
    symbols = req.symbols or [s for s, _ in symbols_with_prices(db)]
    if not symbols:
        raise ACPOError("Aucun historique de cours utilisable : importez des cours dans "
                        "« Données de marché ».")
    repo = PriceRepository(db)
    prices = repo.frame(symbols, start=req.start, end=req.end).dropna(how="all")
    if prices.empty:
        raise ACPOError("Aucun cours utilisable sur la période choisie.")
    status = repo.status_frame(symbols, start=req.start, end=req.end)
    est_share = {s: float((status[s] == "estime").sum() / max(status[s].notna().sum(), 1))
                 for s in symbols if s in status}
    rf, rf_source, warns = usable_risk_free(settings)
    bench = None
    if req.benchmark:
        b = IndexRepository(db).series(req.benchmark, req.start, req.end)
        bench = b if len(b) >= settings.data_quality.min_observations else None
        if bench is None:
            warns.append(f"Historique de l'indice {req.benchmark} insuffisant ({len(b)} "
                         "valeurs) : bêta et alpha non calculés.")
    q = settings.data_quality
    result = analyze_assets(prices, req.frequency, rf_annual=rf, benchmark=bench,
                            benchmark_name=req.benchmark if bench is not None else None,
                            min_obs=q.min_observations, max_missing_ratio=q.max_missing_ratio)
    kept = list(result.metrics)
    if not kept:
        n_dates = len(prices.index)
        raise ACPOError(
            f"Historique trop court : {n_dates} séance(s) de cours en base, alors que l'analyse "
            f"demande au moins {q.min_observations} rendements par titre "
            f"(fréquence {req.frequency.label.lower()}).\n\n"
            "La synchronisation avec brvm.org ne récupère que la dernière séance publiée. "
            "Importez des historiques de cours (Excel ou CSV) dans « Données de marché », "
            "ou essayez le mode démonstration (Paramètres) pour voir l'analyse en action.")
    cov: CovarianceEstimate | None = None
    cov_err: str | None = None
    try:
        cov = estimate_covariance(result.returns[kept], result.annualization.periods_per_year,
                                  req.cov_method, min_obs=q.min_common_observations)
    except ACPOError as exc:
        cov_err = str(exc)
    corr, common = pairwise_correlation(result.returns[kept], q.min_common_observations) \
        if kept else (pd.DataFrame(), pd.DataFrame())
    for s, share in est_share.items():
        if share > 0 and s in result.metrics:
            warns.append(f"{s} : {share:.0%} de cours au statut « estimé » dans les calculs.")
    return AnalysisOutcome(req, result, cov, cov_err, corr, common, est_share, rf_source, warns)
