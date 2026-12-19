"""Frontière efficiente de Markowitz sous contraintes (cahier des charges §9).

Construction : portefeuille de variance minimale (borne gauche), rendement maximal
atteignable (borne haute), puis une grille de rendements cibles R* entre les deux ;
pour chaque R*, min w'Σw s.c. μ'w ≥ R* et les contraintes de l'utilisateur.

Chaque point est résolu par ``engine.optimize`` : il est vérifié contrainte par
contrainte et recoupé avec SciPy quand le problème est continu. Seuls les points au
statut « Optimal (vérifié) » forment la frontière tracée ; les autres sont conservés
et signalés (jamais présentés comme efficients).

Les contraintes de rendement cible et de volatilité maximale de l'utilisateur sont
ignorées pour la construction : elles désignent un point de la frontière, pas sa forme.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise

import numpy as np
import pandas as pd

from acpo.core.enums import SolverStatus
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import (
    Method,
    OptimizationInput,
    max_return_value,
    optimize,
    relax_targets,
)
from acpo.optim.result import OptimizationResult

DEFAULT_POINTS = 25


@dataclass(slots=True)
class PortfolioPoint:
    """Portefeuille quelconque placé dans le plan risque-rendement."""

    label: str
    weights: pd.Series
    expected_return: float
    volatility: float
    sharpe: float | None
    kind: str = "comparaison"            # utilisateur | comparaison | titre
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Frontier:
    points: list[OptimizationResult]          # dans l'ordre des rendements cibles
    targets: list[float]
    min_variance: OptimizationResult
    max_sharpe: OptimizationResult | None
    max_return: float | None
    rf: float | None
    assets: pd.DataFrame                      # rendement, volatilite par titre
    notes: list[str] = field(default_factory=list)

    @property
    def efficient(self) -> list[OptimizationResult]:
        """Points vérifiés optimaux, du moins au plus risqué."""
        return [p for p in self.points if p.is_optimal]

    @property
    def rejected(self) -> list[tuple[float, OptimizationResult]]:
        return [(t, p) for t, p in zip(self.targets, self.points, strict=True)
                if not p.is_optimal]

    def table(self) -> pd.DataFrame:
        """Rendement, volatilité, Sharpe et statut de chaque point de la grille."""
        rows = []
        for t, p in zip(self.targets, self.points, strict=True):
            rows.append({"cible": t, "rendement": p.expected_return,
                         "volatilite": p.volatility, "sharpe": p.sharpe,
                         "titres": len(p.holdings) if p.weights is not None else 0,
                         "statut": p.status.label, "optimal": p.is_optimal})
        return pd.DataFrame(rows)

    def weights_matrix(self) -> pd.DataFrame:
        """Pondérations des points efficients (lignes) par titre (colonnes)."""
        eff = self.efficient
        if not eff:
            return pd.DataFrame()
        return pd.DataFrame([p.weights for p in eff if p.weights is not None]).fillna(0.0)

    def volatility_at(self, ret: float) -> float | None:
        """Volatilité minimale de la frontière pour un rendement donné (interpolation
        linéaire entre points efficients ; ``None`` hors de la plage couverte)."""
        eff = self.efficient
        if len(eff) < 2:
            return None
        r = np.array([p.expected_return for p in eff], dtype=float)
        v = np.array([p.volatility for p in eff], dtype=float)
        if ret < r.min() - 1e-12 or ret > r.max() + 1e-12:
            return None
        order = np.argsort(r)
        return float(np.interp(ret, r[order], v[order]))


def point_of(label: str, weights: Mapping[str, float], inp: OptimizationInput,
             kind: str = "comparaison") -> PortfolioPoint:
    """Place un portefeuille (pondérations sommant à 1) avec les mêmes μ et Σ que la frontière."""
    w = pd.Series({str(k): float(v) for k, v in weights.items() if abs(float(v)) > 1e-12})
    missing = [s for s in w.index if s not in inp.mu.index]
    if missing:
        raise ValueError("Titres hors de l'univers de la frontière (historique insuffisant ou "
                         "exclus par les filtres) : " + ", ".join(missing) + ".")
    if abs(float(w.sum()) - 1.0) > 1e-4:
        raise ValueError(f"La somme des pondérations vaut {w.sum() * 100:.2f} %".replace(".", ",")
                         + " au lieu de 100 %.")
    w = w / float(w.sum())
    full = w.reindex(inp.mu.index).fillna(0.0)
    mu = inp.mu.to_numpy(dtype=float)
    cov = inp.cov.loc[list(inp.mu.index), list(inp.mu.index)].to_numpy(dtype=float)
    x = full.to_numpy(dtype=float)
    ret = float(mu @ x)
    vol = float(np.sqrt(max(x @ cov @ x, 0.0)))
    sharpe = (ret - inp.rf) / vol if inp.rf is not None and vol > 0 else None
    return PortfolioPoint(label, w, ret, vol, sharpe, kind)


def efficient_frontier(inp: OptimizationInput, cons: PortfolioConstraints,
                       n_points: int = DEFAULT_POINTS) -> Frontier:
    if n_points < 3:
        raise ValueError("Au moins 3 points sont nécessaires pour tracer la frontière.")
    base = relax_targets(cons)
    notes: list[str] = []
    if cons.target_return is not None or cons.max_volatility is not None:
        notes.append("Rendement cible et volatilité maximale ignorés pour tracer la frontière "
                     "(ils désignent un point de la courbe, pas sa forme).")
    syms = inp.symbols
    cov = inp.cov.loc[syms, syms]
    assets = pd.DataFrame({"rendement": inp.mu.reindex(syms),
                           "volatilite": np.sqrt(np.clip(np.diag(cov.to_numpy(dtype=float)),
                                                         0, None))}, index=syms)
    mv = optimize(inp, Method.MIN_VARIANCE, base, label="Variance minimale")
    ms = (optimize(inp, Method.MAX_SHARPE, base, label="Sharpe maximal")
          if inp.rf is not None else None)
    if inp.rf is None:
        notes.append("Taux sans risque non renseigné : portefeuille de Sharpe maximal et "
                     "droite de marché des capitaux non calculés.")
    r_hi = max_return_value(syms, inp.mu, base)
    if mv.weights is None or mv.expected_return is None or r_hi is None:
        notes.append("Le portefeuille de variance minimale n'a pas pu être déterminé : "
                     "frontière non tracée.")
        return Frontier([], [], mv, ms, r_hi, inp.rf, assets, notes + mv.reasons)
    r_lo = mv.expected_return
    if r_hi - r_lo <= 1e-9:
        notes.append("Le portefeuille de variance minimale a déjà le rendement maximal "
                     "atteignable : la frontière se réduit à un point.")
        return Frontier([mv], [r_lo], mv, ms, r_hi, inp.rf, assets, notes)
    # Dernier point légèrement en deçà du maximum : à R* = rendement maximal exact, le
    # problème est dégénéré (une seule solution, contrainte saturée) et numériquement fragile.
    span = r_hi - r_lo
    targets = [float(x) for x in np.linspace(r_lo, r_hi - 1e-6 * span, n_points)]
    points: list[OptimizationResult] = [mv]
    for t in targets[1:]:
        p = optimize(inp, Method.TARGET_RETURN, replace(base, target_return=t),
                     label=f"Frontière R* = {t:.2%}")
        points.append(p)
    eff = [p for p in points if p.is_optimal]
    vols = [p.volatility for p in eff if p.volatility is not None]
    if any(b < a - 1e-6 for a, b in pairwise(vols)):
        notes.append("Volatilité non croissante le long de la frontière : résultats numériques "
                     "à examiner (contraintes entières ou matrice mal conditionnée).")
    bad = len(points) - len(eff)
    if bad:
        notes.append(f"{bad} point(s) de la grille non vérifiés optimaux : affichés à part et "
                     "exclus de la courbe.")
    if cons.needs_integer:
        notes.append("Contraintes en nombres entiers (nombre de titres, poids minimal) : la "
                     "frontière n'est pas convexe et peut présenter des ruptures.")
    if inp.rf is not None and ms is not None and ms.is_optimal and not cons.needs_integer:
        notes.append("Droite de marché des capitaux : combinaisons du portefeuille de Sharpe "
                     "maximal et d'un placement au taux sans risque (prêt ou emprunt à ce taux "
                     "supposé possible).")
    if ms is not None and ms.status is SolverStatus.HEURISTIC:
        notes.append("Sharpe maximal obtenu par grille (contraintes entières) : optimalité non "
                     "garantie.")
    return Frontier(points, targets, mv, ms, r_hi, inp.rf, assets, notes)
