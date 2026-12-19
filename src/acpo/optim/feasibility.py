"""Détection des contraintes incompatibles, avec explication en français.

Deux niveaux :

* ``precheck`` : incompatibilités détectables par simple arithmétique, avant
  tout appel au solveur (ex. 5 titres au plus à 15 % maximum = 75 % < 100 %) ;
* ``diagnose_targets`` : après un échec, calcule le rendement maximal atteignable
  et la volatilité minimale atteignable sous les autres contraintes, pour
  expliquer pourquoi un rendement cible ou une volatilité maximale est hors de
  portée.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from acpo.optim.constraints import PortfolioConstraints


def _pct(x: float) -> str:
    return f"{x * 100:.2f} %".replace(".", ",")


def precheck(symbols: Sequence[str], cons: PortfolioConstraints) -> list[str]:
    reasons: list[str] = []
    n = len(symbols)
    if n == 0:
        return ["Aucun titre éligible : vérifiez l'historique des cours et les exclusions."]
    if not 0 <= cons.min_weight <= 1 or not 0 < cons.max_weight <= 1:
        reasons.append("Les pondérations minimale et maximale doivent être comprises entre "
                       "0 % et 100 %.")
    if cons.min_weight > cons.max_weight:
        reasons.append(f"La pondération minimale ({_pct(cons.min_weight)}) dépasse la "
                       f"pondération maximale ({_pct(cons.max_weight)}).")
    if not cons.long_only and not cons.allow_leverage:
        reasons.append("Les positions courtes impliquent une exposition brute supérieure à "
                       "100 %, donc un effet de levier : autorisez le levier ou interdisez les "
                       "positions courtes.")
    if not cons.long_only and cons.max_gross_exposure < 1:
        reasons.append("L'exposition brute maximale ne peut être inférieure à 100 %.")
    lo, hi = cons.min_assets, cons.max_assets
    if lo is not None and lo > n:
        reasons.append(f"Nombre minimal de titres ({lo}) supérieur au nombre de titres "
                       f"éligibles ({n}).")
    if lo is not None and hi is not None and lo > hi:
        reasons.append(f"Nombre minimal de titres ({lo}) supérieur au nombre maximal ({hi}).")
    if hi is not None and hi < 1:
        reasons.append("Le nombre maximal de titres doit être d'au moins 1.")
    ub = cons.upper_bounds(symbols)
    if cons.long_only:
        k = min(n, hi) if hi is not None else n
        best = float(np.sort(ub)[::-1][:k].sum())
        if best < 1 - 1e-9:
            detail = (f"avec au plus {k} titres, " if hi is not None and hi < n else "")
            capped = [s for s in symbols if s in cons.asset_caps
                      and cons.asset_caps[s] < cons.max_weight]
            liq = (f" Les plafonds de liquidité limitent {len(capped)} titre(s)."
                   if capped else "")
            reasons.append(f"Impossible d'investir 100 % du capital : {detail}la somme des "
                           f"pondérations maximales autorisées n'atteint que {_pct(best)}.{liq}")
        if lo is not None and lo * cons.min_weight > 1 + 1e-9:
            reasons.append(f"{lo} titres au minimum à {_pct(cons.min_weight)} chacun "
                           f"représentent {_pct(lo * cons.min_weight)} > 100 %.")
        if cons.sector_max is not None:
            if cons.sector_max <= 0:
                reasons.append("La pondération maximale par secteur doit être positive.")
            groups = cons.sector_groups(symbols)
            cap_total = 0.0
            for idx in groups.values():
                cap_total += min(cons.sector_max, float(np.sort(ub[idx])[::-1].sum()))
            if cap_total < 1 - 1e-9:
                reasons.append(f"Les plafonds sectoriels ({_pct(cons.sector_max)} par secteur, "
                               f"{len(groups)} secteur(s) représenté(s)) ne permettent "
                               f"d'investir que {_pct(cap_total)} du capital.")
    if cons.max_volatility is not None and cons.max_volatility <= 0:
        reasons.append("La volatilité maximale doit être strictement positive.")
    return reasons


def diagnose_targets(symbols: Sequence[str], mu: pd.Series, cov: pd.DataFrame,
                     cons: PortfolioConstraints) -> list[str]:
    """Explique un rendement cible ou une volatilité maximale inatteignable."""
    from acpo.optim import engine

    out: list[str] = []
    base = engine.relax_targets(cons)
    if cons.target_return is not None:
        best = engine.max_return_value(symbols, mu, base)
        if best is not None and best < cons.target_return:
            out.append(f"Rendement cible {_pct(cons.target_return)} inatteignable : le "
                       f"rendement espéré maximal sous les autres contraintes est "
                       f"{_pct(best)}.")
    if cons.max_volatility is not None:
        vmin = engine.min_volatility_value(symbols, cov, base)
        if vmin is not None and vmin > cons.max_volatility:
            out.append(f"Volatilité maximale {_pct(cons.max_volatility)} trop basse : la "
                       f"volatilité minimale atteignable est {_pct(vmin)}.")
    if cons.target_return is not None and cons.max_volatility is not None and not out:
        out.append("Le rendement cible et la volatilité maximale ne sont pas compatibles "
                   "simultanément sous les autres contraintes.")
    return out
