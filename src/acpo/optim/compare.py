"""Comparaison des allocations produites par plusieurs méthodes (cahier des charges §6.H)."""

from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from acpo.optim.result import OptimizationResult


def weights_table(results: Sequence[OptimizationResult]) -> pd.DataFrame:
    cols = {r.method: r.weights for r in results if r.weights is not None}
    if not cols:
        return pd.DataFrame()
    df = pd.DataFrame(cols).fillna(0.0)
    return df[(df.abs() > 1e-7).any(axis=1)]


def metrics_table(results: Sequence[OptimizationResult]) -> pd.DataFrame:
    rows = []
    for r in results:
        rows.append({"Méthode": r.method, "Statut": r.status.label,
                     "Rendement espéré": r.expected_return, "Volatilité": r.volatility,
                     "Sharpe": r.sharpe, "CVaR": r.cvar,
                     "Titres": len(r.holdings) if r.weights is not None else None,
                     "Plus forte ligne": float(r.holdings.abs().max())
                     if r.weights is not None and len(r.holdings) else None})
    return pd.DataFrame(rows).set_index("Méthode")
