"""Moteur d'optimisation de portefeuille (cahier des charges §6).

Méthodes (rendements et covariance annuels) :

* variance minimale : min w'Σw ;
* Markowitz à rendement cible : min w'Σw  s.c. μ'w ≥ R* ;
* rendement maximal sous risque maximal : max μ'w  s.c. √(w'Σw) ≤ σ* ;
* Sharpe maximal : max (μ'w − Rf)/√(w'Σw), résolu exactement par la
  transformation de Charnes-Cooper (y = κw) en problème quadratique convexe ;
* CVaR minimale : formulation linéaire de Rockafellar et Uryasev (2000) sur les
  scénarios historiques de rendements périodiques ;
* Black-Litterman : rendements a posteriori (module ``black_litterman``) puis
  Sharpe maximal.

Toutes les méthodes partagent le même ensemble de contraintes. Les contraintes
de cardinalité et de pondération minimale des titres détenus sont traitées en
nombres entiers (solveur SCIP). Sans solveur entier, une heuristique est
appliquée et le résultat porte le statut « heuristique ».

Résolution avec CVXPY (Clarabel pour les problèmes continus, HiGHS pour les
problèmes linéaires, SCIP pour les problèmes en nombres entiers). Les solutions
continues de variance minimale et à rendement cible sont recoupées avec SciPy
(SLSQP). Chaque solution est vérifiée contrainte par contrainte (``result.verify``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd

from acpo.core.enums import SolverStatus
from acpo.optim.constraints import PortfolioConstraints
from acpo.optim.feasibility import diagnose_targets, precheck
from acpo.optim.result import TOL, Check, OptimizationResult, clean_weights, verify
from acpo.quant.descriptive import historical_cvar


class Method(StrEnum):
    MIN_VARIANCE = "Variance minimale"
    TARGET_RETURN = "Markowitz — rendement cible"
    MAX_SHARPE = "Sharpe maximal"
    MAX_RETURN = "Rendement maximal sous risque maximal"
    MIN_CVAR = "CVaR minimale"
    BLACK_LITTERMAN = "Black-Litterman"


SHARPE_GRID_POINTS = 15


@dataclass(frozen=True, slots=True)
class OptimizationInput:
    mu: pd.Series                       # rendements espérés annuels
    cov: pd.DataFrame                   # covariance annuelle
    periods_per_year: float
    rf: float | None = None             # taux sans risque annuel documenté
    scenarios: pd.DataFrame | None = None   # rendements périodiques (CVaR)

    @property
    def symbols(self) -> list[str]:
        return [str(s) for s in self.mu.index]

    def __post_init__(self) -> None:
        if list(self.cov.index) != list(self.mu.index) or list(self.cov.columns) != list(
                self.mu.index):
            raise ValueError("μ et Σ doivent porter sur les mêmes titres, dans le même ordre.")


# ----------------------------------------------------------------------------- outils CVXPY

def _cp() -> Any:
    import cvxpy as cp

    return cp


def _psd(cov: pd.DataFrame | np.ndarray) -> np.ndarray:
    m = np.asarray(cov, dtype=float)
    out: np.ndarray = (m + m.T) / 2.0
    return out


def _chol(cov: np.ndarray) -> np.ndarray:
    jitter = 1e-12 * max(float(np.trace(cov)), 1e-12)
    return np.linalg.cholesky(cov + jitter * np.eye(len(cov)))


def _feasible_set(cp: Any, w: Any, syms: Sequence[str], cons: PortfolioConstraints,
                  mu: np.ndarray | None, chol: np.ndarray | None, *, scale: Any = 1.0,
                  integer: bool) -> list[Any]:
    """Contraintes communes. ``scale`` = κ pour la formulation de Charnes-Cooper."""
    n = len(syms)
    ub = cons.upper_bounds(syms)
    out: list[Any] = [cp.sum(w) == scale, w <= ub * scale]
    if cons.long_only:
        out.append(w >= 0)
    else:
        out += [w >= -ub * scale, cp.norm1(w) <= cons.max_gross_exposure * scale]
    if integer:
        z = cp.Variable(n, boolean=True)
        out.append(w <= cp.multiply(ub, z))
        if cons.long_only:
            if cons.min_weight > 0:
                out.append(w >= cons.min_weight * z)
        else:
            out.append(w >= -cp.multiply(ub, z))
        if cons.min_assets is not None:
            out.append(cp.sum(z) >= cons.min_assets)
        if cons.max_assets is not None:
            out.append(cp.sum(z) <= cons.max_assets)
    if cons.sector_max is not None:
        for idx in cons.sector_groups(syms).values():
            out.append(cp.sum(w[idx]) <= cons.sector_max * scale)
    if cons.target_return is not None and mu is not None:
        out.append(mu @ w >= cons.target_return * scale)
    if cons.max_volatility is not None and chol is not None:
        out.append(cp.norm(chol.T @ w) <= cons.max_volatility * scale)
    return out


def _installed() -> set[str]:
    return set(_cp().installed_solvers())


def _solve(prob: Any, *, integer: bool, linear: bool) -> tuple[str, str]:
    cp = _cp()
    order = (["SCIP"] if integer else ["HIGHS", "CLARABEL", "ECOS", "SCS"] if linear
             else ["CLARABEL", "ECOS", "SCS"])
    available = [s for s in order if s in _installed()]
    if not available:
        return "solver_error", "aucun"
    last_err = ""
    for name in available:
        try:
            prob.solve(solver=name)
            return str(prob.status), name
        except cp.error.SolverError as exc:
            last_err = str(exc)
            continue
    return "solver_error:" + last_err, available[-1]


def _status(raw: str) -> SolverStatus:
    if raw == "optimal":
        return SolverStatus.OPTIMAL
    if raw == "optimal_inaccurate":
        return SolverStatus.OPTIMAL_INACCURATE
    if raw.startswith("infeasible"):
        return SolverStatus.INFEASIBLE
    if raw.startswith("unbounded"):
        return SolverStatus.UNBOUNDED
    if raw.startswith("solver_error"):
        return SolverStatus.ERROR
    return SolverStatus.NOT_CONVERGED


def relax_targets(cons: PortfolioConstraints) -> PortfolioConstraints:
    return replace(cons, target_return=None, max_volatility=None)


def _can_use_integer(cons: PortfolioConstraints) -> bool:
    return cons.needs_integer and "SCIP" in _installed()


# ----------------------------------------------------------------------------- briques

def _solve_basic(syms: Sequence[str], mu: np.ndarray, cov: np.ndarray,
                 cons: PortfolioConstraints, objective: str,
                 scenarios: np.ndarray | None = None, level: float = 0.95
                 ) -> tuple[np.ndarray | None, str, str]:
    """Résout un problème « direct » ; renvoie (w, statut brut, solveur)."""
    cp = _cp()
    integer = _can_use_integer(cons)
    n = len(syms)
    w = cp.Variable(n)
    chol = _chol(cov) if cons.max_volatility is not None else None
    cs = _feasible_set(cp, w, syms, cons, mu, chol, integer=integer)
    linear = cons.max_volatility is None
    if objective == "variance":
        obj = cp.Minimize(cp.quad_form(w, cp.psd_wrap(cov)))
        linear = False
    elif objective == "return":
        obj = cp.Maximize(mu @ w)
    elif objective == "cvar":
        assert scenarios is not None
        t = scenarios.shape[0]
        alpha = cp.Variable()
        u = cp.Variable(t, nonneg=True)
        cs.append(u >= -scenarios @ w - alpha)
        obj = cp.Minimize(alpha + cp.sum(u) / ((1.0 - level) * t))
    else:  # pragma: no cover - garde-fou
        raise ValueError(objective)
    prob = cp.Problem(obj, cs)
    raw, solver = _solve(prob, integer=integer, linear=linear)
    if w.value is None or raw not in ("optimal", "optimal_inaccurate"):
        return None, raw, solver
    return np.asarray(w.value, dtype=float), raw, solver


def max_return_value(syms: Sequence[str], mu: pd.Series, cons: PortfolioConstraints
                     ) -> float | None:
    m = mu.reindex(list(syms)).to_numpy(dtype=float)
    w, _raw, _ = _solve_basic(syms, m, np.eye(len(syms)), relax_targets(cons), "return")
    return float(m @ w) if w is not None else None


def min_volatility_value(syms: Sequence[str], cov: pd.DataFrame, cons: PortfolioConstraints
                         ) -> float | None:
    c = _psd(cov.reindex(index=list(syms), columns=list(syms)))
    w, _raw, _ = _solve_basic(syms, np.zeros(len(syms)), c, relax_targets(cons), "variance")
    return float(np.sqrt(max(w @ c @ w, 0.0))) if w is not None else None


def _heuristic_integer(syms: Sequence[str], mu: np.ndarray, cov: np.ndarray,
                       cons: PortfolioConstraints, objective: str,
                       scenarios: np.ndarray | None, level: float
                       ) -> tuple[np.ndarray | None, str, str, list[str]]:
    """Sans solveur entier : relaxation continue, sélection des plus fortes pondérations,
    puis nouvelle résolution restreinte aux titres retenus."""
    relaxed = replace(cons, min_weight=0.0, min_assets=None, max_assets=None)
    w0, raw, solver = _solve_basic(syms, mu, cov, relaxed, objective, scenarios, level)
    if w0 is None:
        return None, raw, solver, []
    order = np.argsort(-np.abs(w0))
    k = len(syms) if cons.max_assets is None else min(cons.max_assets, len(syms))
    k = max(k if cons.max_assets is not None else int((np.abs(w0) > 1e-6).sum()),
            cons.min_assets or 1)
    keep = sorted(order[:k].tolist())
    sub = [syms[i] for i in keep]
    caps = dict(cons.asset_caps)
    sub_cons = replace(relaxed, asset_caps=caps)
    w1, raw, solver = _solve_basic(sub, mu[keep], cov[np.ix_(keep, keep)], sub_cons, objective,
                                   scenarios[:, keep] if scenarios is not None else None, level)
    if w1 is None:
        return None, raw, solver, []
    if cons.min_weight > 0 and (w1[np.abs(w1) > 1e-7] < cons.min_weight - TOL).any():
        sub_cons = replace(sub_cons, asset_caps=caps)
        lb_cons = sub_cons
        cp = _cp()
        w = cp.Variable(len(sub))
        cs = _feasible_set(cp, w, sub, lb_cons, mu[keep], None, integer=False)
        cs.append(w >= cons.min_weight)
        prob = cp.Problem(cp.Minimize(cp.quad_form(w, cp.psd_wrap(cov[np.ix_(keep, keep)]))),
                          cs)
        raw, solver = _solve(prob, integer=False, linear=False)
        if w.value is None:
            return None, raw, solver, []
        w1 = np.asarray(w.value, dtype=float)
    full = np.zeros(len(syms))
    full[keep] = w1
    return full, raw, solver, [
        "Solveur en nombres entiers indisponible : contraintes de cardinalité / pondération "
        "minimale traitées par heuristique (sélection puis réoptimisation) — optimalité non "
        "garantie."]


def _scipy_crosscheck(mu: np.ndarray, cov: np.ndarray, syms: Sequence[str],
                      cons: PortfolioConstraints, w_cvx: np.ndarray) -> Check | None:
    """Recoupement indépendant (SLSQP) pour les problèmes continus de variance minimale."""
    if cons.needs_integer or not cons.long_only or cons.max_volatility is not None:
        return None
    from scipy.optimize import minimize

    n = len(syms)
    ub = cons.upper_bounds(syms)
    cs: list[dict[str, Any]] = [{"type": "eq", "fun": lambda x: x.sum() - 1.0,
                                 "jac": lambda x: np.ones(n)}]
    if cons.target_return is not None:
        tr = cons.target_return
        cs.append({"type": "ineq", "fun": lambda x: mu @ x - tr, "jac": lambda x: mu})
    if cons.sector_max is not None:
        for idx in cons.sector_groups(syms).values():
            mask = np.zeros(n)
            mask[idx] = 1.0
            cap = cons.sector_max
            cs.append({"type": "ineq", "fun": lambda x, m=mask, c=cap: c - m @ x,
                       "jac": lambda x, m=mask: -m})
    x0 = np.clip(np.full(n, 1.0 / n), 0, ub)
    res = minimize(lambda x: x @ cov @ x, x0, jac=lambda x: 2 * cov @ x, method="SLSQP",
                   bounds=list(zip(np.zeros(n), ub, strict=True)), constraints=cs,
                   options={"ftol": 1e-14, "maxiter": 1000})
    if not res.success:
        return Check("Contrôle SciPy (SLSQP)", True,
                     f"solution de contrôle non obtenue ({res.message}) — non bloquant")
    v_cvx, v_sp = float(w_cvx @ cov @ w_cvx), float(res.x @ cov @ res.x)
    ok = v_cvx <= v_sp * (1 + 1e-4) + 1e-12
    return Check("Contrôle SciPy (SLSQP)", ok,
                 f"variance CVXPY {v_cvx:.6e} / SciPy {v_sp:.6e}"
                 + ("" if ok else " : la solution de contrôle est meilleure"))


# ----------------------------------------------------------------------------- Sharpe

def _max_sharpe_continuous(syms: Sequence[str], mu: np.ndarray, cov: np.ndarray, rf: float,
                           cons: PortfolioConstraints) -> tuple[np.ndarray | None, str, str]:
    cp = _cp()
    n = len(syms)
    y = cp.Variable(n)
    k = cp.Variable(nonneg=True)
    chol = _chol(cov) if cons.max_volatility is not None else None
    cs = _feasible_set(cp, y, syms, cons, mu, chol, scale=k, integer=False)
    cs.append((mu - rf) @ y == 1.0)
    prob = cp.Problem(cp.Minimize(cp.quad_form(y, cp.psd_wrap(cov))), cs)
    raw, solver = _solve(prob, integer=False, linear=False)
    if y.value is None or k.value is None or raw not in ("optimal", "optimal_inaccurate") \
            or float(k.value) <= 1e-12:
        return None, raw, solver
    return np.asarray(y.value, dtype=float) / float(k.value), raw, solver


def _max_sharpe_grid(syms: Sequence[str], mu: np.ndarray, cov: np.ndarray, rf: float,
                     cons: PortfolioConstraints) -> tuple[np.ndarray | None, str, str, list[str]]:
    """Contraintes entières : meilleur Sharpe le long d'une grille de la frontière."""
    base = relax_targets(cons)
    w_min, raw, solver = _solve_basic(syms, mu, cov, base, "variance")
    w_max, raw2, _ = _solve_basic(syms, mu, cov, base, "return")
    if w_min is None or w_max is None:
        return None, raw if w_min is None else raw2, solver, []
    r_lo, r_hi = float(mu @ w_min), float(mu @ w_max)
    best: tuple[float, np.ndarray] | None = None
    for r in np.linspace(r_lo, r_hi, SHARPE_GRID_POINTS):
        c = replace(cons, target_return=float(r) - 1e-9)
        w, _raw_r, solver = _solve_basic(syms, mu, cov, c, "variance")
        if w is None:
            continue
        vol = float(np.sqrt(max(w @ cov @ w, 1e-18)))
        sr = (float(mu @ w) - rf) / vol
        if best is None or sr > best[0]:
            best = (sr, w)
    if best is None:
        return None, "infeasible", solver, []
    return best[1], "optimal", solver, [
        f"Contraintes en nombres entiers : Sharpe maximal recherché sur une grille de "
        f"{SHARPE_GRID_POINTS} portefeuilles de la frontière efficiente — optimalité non "
        "garantie entre deux points."]


# ----------------------------------------------------------------------------- point d'entrée

def optimize(inp: OptimizationInput, method: Method, cons: PortfolioConstraints, *,
             cvar_level: float = 0.95, label: str | None = None) -> OptimizationResult:
    syms = inp.symbols
    name = label or method.value
    mu = inp.mu.to_numpy(dtype=float)
    cov = _psd(inp.cov)
    reasons = precheck(syms, cons)
    if method is Method.TARGET_RETURN and cons.target_return is None:
        reasons.append("Indiquez un rendement cible annuel.")
    if method is Method.MAX_RETURN and cons.max_volatility is None:
        reasons.append("Indiquez une volatilité maximale annuelle.")
    if method in (Method.MAX_SHARPE, Method.BLACK_LITTERMAN) and inp.rf is None:
        reasons.append("Le ratio de Sharpe exige un taux sans risque daté et sourcé "
                       "(Paramètres).")
    if method is Method.MIN_CVAR:
        if inp.scenarios is None or inp.scenarios.dropna().shape[0] < 20:
            reasons.append("CVaR : au moins 20 scénarios historiques communs sont nécessaires.")
        if not 0.5 < cvar_level < 1:
            reasons.append("Le niveau de CVaR doit être compris entre 50 % et 100 %.")
    if reasons:
        return OptimizationResult(name, SolverStatus.INFEASIBLE, None, reasons=reasons,
                                  messages=["Contraintes incompatibles : aucun calcul lancé."])
    scen = (inp.scenarios[syms].dropna().to_numpy(dtype=float)
            if inp.scenarios is not None else None)
    messages: list[str] = []
    w: np.ndarray | None
    if method in (Method.MAX_SHARPE, Method.BLACK_LITTERMAN):
        assert inp.rf is not None
        best_r = max_return_value(syms, inp.mu, cons)
        if best_r is not None and best_r <= inp.rf:
            return OptimizationResult(name, SolverStatus.INFEASIBLE, None, reasons=[
                f"Aucun portefeuille admissible n'a un rendement espéré ({best_r:.2%}) supérieur "
                f"au taux sans risque ({inp.rf:.2%}) : le ratio de Sharpe maximal n'est pas "
                "défini (il serait négatif)."])
        if cons.needs_integer:
            w, raw, solver, extra = _max_sharpe_grid(syms, mu, cov, inp.rf, cons)
            messages += extra
            if "SCIP" not in _installed():
                messages.append("Solveur entier indisponible.")
                raw = "solver_error" if w is None else raw
        else:
            w, raw, solver = _max_sharpe_continuous(syms, mu, cov, inp.rf, cons)
    else:
        objective = {Method.MIN_VARIANCE: "variance", Method.TARGET_RETURN: "variance",
                     Method.MAX_RETURN: "return", Method.MIN_CVAR: "cvar"}[method]
        if cons.needs_integer and "SCIP" not in _installed():
            w, raw, solver, extra = _heuristic_integer(syms, mu, cov, cons, objective, scen,
                                                       cvar_level)
            messages += extra
        else:
            w, raw, solver = _solve_basic(syms, mu, cov, cons, objective, scen, cvar_level)
    status = _status(raw)
    if w is None:
        res = OptimizationResult(name, status if status is not SolverStatus.OPTIMAL
                                 else SolverStatus.NOT_CONVERGED, None, solver=solver,
                                 messages=messages)
        if status is SolverStatus.INFEASIBLE:
            res.reasons = diagnose_targets(syms, inp.mu, inp.cov, cons) or [
                "Les contraintes choisies n'admettent aucune solution."]
        return res
    w = clean_weights(w)
    weights = pd.Series(w, index=syms, name=name)
    checks = verify(weights, cons, inp.mu, inp.cov)
    if method in (Method.MIN_VARIANCE, Method.TARGET_RETURN):
        cc = _scipy_crosscheck(mu, cov, syms, cons, w)
        if cc is not None:
            checks.append(cc)
    ret = float(mu @ w)
    vol = float(np.sqrt(max(w @ cov @ w, 0.0)))
    sharpe = (ret - inp.rf) / vol if inp.rf is not None and vol > 0 else None
    cvar = None
    if scen is not None and scen.size:
        cvar = historical_cvar(scen @ w, cvar_level)
    if messages and status is SolverStatus.OPTIMAL:
        status = SolverStatus.HEURISTIC
    if status is SolverStatus.OPTIMAL and not all(c.ok for c in checks):
        failed = [c for c in checks if not c.ok]
        status = (SolverStatus.OPTIMAL_INACCURATE if all("SciPy" in c.name for c in failed)
                  else SolverStatus.CONSTRAINTS_VIOLATED)
    return OptimizationResult(name, status, weights, ret, vol, sharpe, cvar, solver, checks,
                              messages)
