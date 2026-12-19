"""Moteur de backtesting (cahier des charges §13).

Principes :

* **Pas de biais d'anticipation** : à une date de rééquilibrage t, seuls les rendements
  connus à la clôture de t (dates ≤ t) servent à l'estimation ; les pondérations
  s'appliquent au rendement de la période suivante (t → t+1).
* **Séparation chronologique** : la période de test commence après la première fenêtre
  d'estimation complète (entraînement) ; fenêtre glissante (longueur fixe) ou croissante.
* **Pas de biais de survivance** : à chaque date, l'univers est limité aux titres cotés
  (référentiel : dates d'introduction et de radiation) et effectivement cotés pendant la
  période ; un titre sortant de la cote est vendu au dernier cours connu (trésorerie).
* **Données manquantes** : une période sans cotation laisse le cours inchangé (rendement
  nul, le rattrapage a lieu à la cotation suivante) ; un titre non coté à t ne peut être ni
  acheté ni vendu : sa ligne est figée et le reste du portefeuille est réalloué.
* **Coûts** : coût proportionnel × rotation (Σ|w_cible − w_dérivé|), déduit de la valeur
  du portefeuille à chaque rééquilibrage.
* Une allocation n'est appliquée que si l'optimiseur la déclare « Optimal (vérifié) » ;
  sinon les pondérations courantes sont conservées et l'événement est journalisé.
* Calcul entièrement déterministe : mêmes données, mêmes résultats.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum

import numpy as np
import pandas as pd

from acpo.core.errors import ACPOError
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.engine import Method, OptimizationInput, optimize
from acpo.quant.covariance import CovarianceMethod, estimate_covariance
from acpo.quant.descriptive import drawdown


class Strategy(StrEnum):
    BUY_HOLD = "Achat-conservation"
    EQUAL_WEIGHT = "Équipondéré rééquilibré"
    MIN_VARIANCE = "Variance minimale"
    MAX_SHARPE = "Sharpe maximal"
    TARGET_RETURN = "Markowitz (rendement cible)"
    MIN_CVAR = "CVaR minimale"


class WindowType(StrEnum):
    ROLLING = "Fenêtre glissante"
    EXPANDING = "Fenêtre croissante"


_METHOD = {Strategy.MIN_VARIANCE: Method.MIN_VARIANCE, Strategy.MAX_SHARPE: Method.MAX_SHARPE,
           Strategy.TARGET_RETURN: Method.TARGET_RETURN, Strategy.MIN_CVAR: Method.MIN_CVAR}


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    strategies: Sequence[Strategy]
    periods_per_year: float
    window: int = 52                     # périodes d'entraînement (et longueur glissante)
    window_type: WindowType = WindowType.ROLLING
    rebalance_every: int = 4             # périodes entre deux rééquilibrages
    cost_rate: float | None = None       # taux global par unité de montant négocié
    constraints: PortfolioConstraints = field(default_factory=PortfolioConstraints)
    cov_method: CovarianceMethod = CovarianceMethod.LEDOIT_WOLF
    rf: float | None = None              # taux sans risque annuel documenté
    target_return: float | None = None
    cvar_level: float = 0.95
    min_obs: int | None = None           # rendements requis par titre dans la fenêtre
    capital: float = 10_000_000.0

    def required_obs(self) -> int:
        return self.min_obs if self.min_obs is not None else max(int(self.window * 0.8), 20)


@dataclass(frozen=True, slots=True)
class Event:
    date: pd.Timestamp
    strategy: str
    message: str


@dataclass(slots=True)
class StrategyResult:
    strategy: Strategy
    equity: pd.Series                    # valeur du portefeuille (FCFA), nette de coûts
    returns: pd.Series                   # rendements périodiques nets
    weights: pd.DataFrame                # pondérations cibles à chaque rééquilibrage
    turnover: pd.Series                  # rotation à chaque rééquilibrage
    costs: float                         # total des coûts (FCFA)
    rebalances: int
    skipped: int                         # rééquilibrages non effectués


@dataclass(slots=True)
class BacktestResult:
    config: BacktestConfig
    results: list[StrategyResult]
    train_start: pd.Timestamp
    test_start: pd.Timestamp
    end: pd.Timestamp
    benchmark: pd.Series | None          # valeur de l'indice ramenée au capital initial
    events: list[Event]
    excluded: dict[Strategy, str]
    notes: list[str]


def prepare_returns(prices: pd.DataFrame, listed: pd.DataFrame | None = None
                    ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rendements périodiques et matrice des titres négociables.

    Le cours est reporté uniquement entre la première et la dernière cotation de chaque
    titre (et pendant sa période de cotation) ; jamais avant ni après.
    """
    p = prices.sort_index()
    span = p.ffill().notna() & p.bfill().notna()
    if listed is not None:
        span &= listed.reindex(index=p.index, columns=p.columns).fillna(False).astype(bool)
    filled = p.ffill().where(span)
    rets = filled / filled.shift(1) - 1
    rets = rets.where(span & span.shift(1, fill_value=False))
    tradable = p.notna() & span
    return rets, tradable


def _metrics_inputs(window: pd.DataFrame, n_per: float, cfg: BacktestConfig
                    ) -> OptimizationInput:
    est = estimate_covariance(window, n_per, cfg.cov_method,
                              min_obs=min(cfg.required_obs(), len(window)))
    est.require_well_conditioned()
    syms = [str(s) for s in est.annual.index]
    mu = window[syms].mean() * n_per
    return OptimizationInput(mu, est.annual.loc[syms, syms], n_per, cfg.rf,
                             window[syms].dropna())


def _target(strategy: Strategy, cfg: BacktestConfig, window: pd.DataFrame,
            eligible: list[str]) -> tuple[pd.Series | None, str]:
    """Pondérations cibles (somme 1, titres éligibles) ou (None, motif)."""
    if not eligible:
        return None, "aucun titre éligible"
    if strategy in (Strategy.BUY_HOLD, Strategy.EQUAL_WEIGHT):
        return pd.Series(1.0 / len(eligible), index=eligible), ""
    if len(eligible) < 2:
        return None, "moins de deux titres éligibles"
    try:
        inp = _metrics_inputs(window[eligible], cfg.periods_per_year, cfg)
    except ACPOError as exc:
        return None, f"estimation impossible ({exc})"
    cons = cfg.constraints
    if strategy is Strategy.TARGET_RETURN:
        cons = replace(cons, target_return=cfg.target_return)
    res = optimize(inp, _METHOD[strategy], cons, cvar_level=cfg.cvar_level)
    if not res.is_optimal or res.weights is None:
        why = "; ".join(res.reasons[:1]) if res.reasons else ""
        return None, f"optimiseur : {res.status.label}" + (f" ({why})" if why else "")
    return res.holdings / float(res.holdings.sum()), ""


def _simulate(strategy: Strategy, cfg: BacktestConfig, rets: pd.DataFrame,
              tradable: pd.DataFrame, i0: int, events: list[Event]) -> StrategyResult:
    dates = rets.index
    syms = list(rets.columns)
    w = pd.Series(0.0, index=syms)       # pondérations risquées (le reste : trésorerie)
    value = cfg.capital
    vals = {dates[i0]: value}
    hist: dict[pd.Timestamp, pd.Series] = {}
    turns: dict[pd.Timestamp, float] = {}
    costs = 0.0
    n_reb = n_skip = 0
    rate = cfg.cost_rate or 0.0
    for i in range(i0, len(dates) - 1):
        t = dates[i]
        is_reb = (i == i0) or (strategy is not Strategy.BUY_HOLD
                               and (i - i0) % cfg.rebalance_every == 0)
        if is_reb:
            lo = 0 if cfg.window_type is WindowType.EXPANDING else i - cfg.window + 1
            window = rets.iloc[max(lo, 0):i + 1]          # dates ≤ t uniquement
            counts = window.notna().sum()
            row = tradable.iloc[i]
            frozen = [s for s in syms if w[s] > 0 and not row[s]]
            eligible = [s for s in syms if row[s] and counts[s] >= cfg.required_obs()]
            target, why = _target(strategy, cfg, window, eligible)
            if target is None:
                n_skip += 1
                events.append(Event(t, strategy.value, f"Rééquilibrage non effectué : {why}. "
                                    "Pondérations courantes conservées."))
            else:
                budget = 1.0 - float(w[frozen].sum())
                new = pd.Series(0.0, index=syms)
                new[frozen] = w[frozen]
                new[target.index] = target * budget
                if frozen:
                    events.append(Event(t, strategy.value, "Non négociables à cette date "
                                        "(lignes figées) : " + ", ".join(frozen) + "."))
                turnover = float((new - w).abs().sum())
                cost = turnover * rate * value
                value -= cost
                costs += cost
                w = new
                n_reb += 1
                hist[t] = new[new > 0]
                turns[t] = turnover
        # Période suivante : t → t+1
        r = rets.iloc[i + 1]
        held = w[w > 0]
        gone = [s for s in held.index if pd.isna(r[s]) and not tradable[s].iloc[i + 1:].any()]
        rr = r.reindex(held.index).fillna(0.0)
        gross = float((held * rr).sum())
        start_value = value
        value *= 1.0 + gross
        if value > 0:
            w = w * (1.0 + r.reindex(syms).fillna(0.0)) * start_value / value
        if gone:
            events.append(Event(dates[i + 1], strategy.value, "Titres sortis de la cote ou "
                                "sans cotation ultérieure, vendus au dernier cours : "
                                + ", ".join(gone) + "."))
            w[gone] = 0.0
        vals[dates[i + 1]] = value
    v = pd.Series(vals).sort_index()
    ret = v.pct_change().dropna()
    return StrategyResult(strategy, v, ret, pd.DataFrame(hist).T.fillna(0.0),
                          pd.Series(turns, dtype=float), costs, n_reb, n_skip)


def run_backtest(prices: pd.DataFrame, cfg: BacktestConfig, *,
                 listed: pd.DataFrame | None = None,
                 benchmark: pd.Series | None = None) -> BacktestResult:
    if cfg.window < 10:
        raise ACPOError("La fenêtre d'estimation doit compter au moins 10 périodes.")
    if cfg.rebalance_every < 1:
        raise ACPOError("La fréquence de rééquilibrage doit être d'au moins une période.")
    rets, tradable = prepare_returns(prices, listed)
    i0 = cfg.window                        # rendements 1..window : entraînement
    if len(rets) < i0 + 2:
        raise ACPOError(f"Historique trop court : {len(rets)} périodes pour une fenêtre "
                        f"d'entraînement de {cfg.window} périodes (au moins "
                        f"{cfg.window + 2} nécessaires).")
    excluded: dict[Strategy, str] = {}
    for s in cfg.strategies:
        if s is Strategy.MAX_SHARPE and cfg.rf is None:
            excluded[s] = "taux sans risque non renseigné"
        elif s is Strategy.TARGET_RETURN and cfg.target_return is None:
            excluded[s] = "rendement cible non renseigné"
    events: list[Event] = []
    results = [_simulate(s, cfg, rets, tradable, i0, events)
               for s in cfg.strategies if s not in excluded]
    bench = None
    if benchmark is not None and not benchmark.empty:
        b = benchmark.sort_index().reindex(rets.index).ffill()
        b = b.iloc[i0:]
        if b.notna().all():
            bench = b / float(b.iloc[0]) * cfg.capital
    notes = [
        f"Entraînement : {rets.index[1]:%d/%m/%Y} → {rets.index[i0]:%d/%m/%Y} ({cfg.window} "
        f"périodes) ; test : {rets.index[i0]:%d/%m/%Y} → {rets.index[-1]:%d/%m/%Y}.",
        f"{cfg.window_type.value} ; rééquilibrage toutes les {cfg.rebalance_every} périodes ; "
        f"un titre doit compter au moins {cfg.required_obs()} rendements dans la fenêtre.",
        "Estimation à chaque date avec les seules données disponibles à cette date.",
        "Trésorerie non rémunérée ; dividendes inclus seulement si les cours sont ajustés.",
    ]
    notes.append(f"Coûts : {cfg.cost_rate * 100:.3f} % du montant négocié, déduits à chaque "
                 "rééquilibrage (achat initial compris).".replace(".", ",", 1)
                 if cfg.cost_rate is not None else
                 "Coûts de transaction non renseignés (Paramètres) : performances brutes.")
    if benchmark is not None and bench is None:
        notes.append("Indice de référence incomplet sur la période de test : non affiché.")
    return BacktestResult(cfg, results, rets.index[0], rets.index[i0], rets.index[-1], bench,
                          events, excluded, notes)


def performance(values: pd.Series, periods_per_year: float, rf: float | None = None,
                benchmark: pd.Series | None = None) -> dict[str, float | None]:
    """Indicateurs d'une série de valeurs : rendement total et annualisé (géométrique),
    volatilité, Sharpe, perte maximale, et face à l'indice : tracking error, ratio
    d'information, bêta."""
    r = values.pct_change().dropna()
    n = len(r)
    total = float(values.iloc[-1] / values.iloc[0] - 1)
    ann = float((1 + total) ** (periods_per_year / n) - 1) if n else None
    vol = float(r.std(ddof=1) * np.sqrt(periods_per_year)) if n > 1 else None
    out: dict[str, float | None] = {
        "rendement_total": total, "rendement_annuel": ann, "volatilite": vol,
        "sharpe": ((ann - rf) / vol if rf is not None and vol and ann is not None else None),
        "perte_max": drawdown(r).max_drawdown if n else None,
        "tracking_error": None, "ratio_information": None, "beta": None}
    if benchmark is not None:
        b = benchmark.reindex(values.index).pct_change().dropna()
        common = r.index.intersection(b.index)
        if len(common) > 2:
            diff = r[common] - b[common]
            te = float(diff.std(ddof=1) * np.sqrt(periods_per_year))
            out["tracking_error"] = te
            out["ratio_information"] = (float(diff.mean() * periods_per_year) / te
                                        if te > 0 else None)
            vb = float(b[common].var(ddof=1))
            out["beta"] = float(np.cov(r[common], b[common], ddof=1)[0, 1] / vb) if vb else None
    return out
