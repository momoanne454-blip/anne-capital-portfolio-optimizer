"""Diagnostic de l'environnement d'exécution (dépendances, solveurs)."""

from __future__ import annotations

import importlib
import importlib.metadata as md
import platform
import sys
from dataclasses import dataclass, field

REQUIRED = {
    "numpy": "numpy", "pandas": "pandas", "scipy": "scipy", "cvxpy": "cvxpy",
    "sklearn": "scikit-learn", "statsmodels": "statsmodels", "plotly": "plotly",
    "matplotlib": "matplotlib", "openpyxl": "openpyxl", "reportlab": "reportlab",
    "PySide6": "PySide6", "lxml": "lxml",
}
# Solveurs CVXPY utiles : continus (QP/SOCP/LP) et en nombres entiers (cardinalité).
CONTINUOUS_SOLVERS = ("CLARABEL", "OSQP", "ECOS", "SCS")
MIP_SOLVERS = ("SCIP", "GUROBI", "MOSEK", "CPLEX")


@dataclass(slots=True)
class EnvironmentReport:
    python: str
    platform: str
    packages: dict[str, str | None] = field(default_factory=dict)
    solvers: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def format(self) -> str:
        lines = [f"Python      : {self.python}", f"Plateforme  : {self.platform}", "",
                 "Bibliothèques :"]
        for dist, ver in self.packages.items():
            lines.append(f"  {dist:<14} {ver or 'MANQUANTE'}")
        lines += ["", "Solveurs CVXPY : " + (", ".join(self.solvers) or "aucun")]
        if self.errors:
            lines += ["", "ERREURS :"] + [f"  • {e}" for e in self.errors]
        if self.warnings:
            lines += ["", "Avertissements :"] + [f"  • {w}" for w in self.warnings]
        lines += ["", "Environnement OK." if self.ok else "Environnement INCOMPLET."]
        return "\n".join(lines)


def check_environment() -> EnvironmentReport:
    rep = EnvironmentReport(python=sys.version.split()[0],
                            platform=f"{platform.system()} {platform.release()}")
    for module, dist in REQUIRED.items():
        try:
            rep.packages[dist] = md.version(dist)
            importlib.import_module(module)
        except Exception as exc:
            rep.packages[dist] = None
            rep.errors.append(f"{dist} indisponible ({type(exc).__name__}: {exc}).")
    try:
        import cvxpy as cp

        rep.solvers = sorted(cp.installed_solvers())  # type: ignore[no-untyped-call]
    except Exception:  # cvxpy déjà signalé ci-dessus
        rep.solvers = []
    if not any(s in rep.solvers for s in CONTINUOUS_SOLVERS):
        rep.errors.append("Aucun solveur convexe continu disponible (Clarabel, OSQP, ECOS, SCS).")
    if not any(s in rep.solvers for s in MIP_SOLVERS):
        rep.warnings.append(
            "Aucun solveur en nombres entiers (SCIP…) : les contraintes de nombre "
            "minimal/maximal de titres seront traitées par heuristique, signalée "
            "comme non garantie optimale. Installation : pip install acpo[mip]."
        )
    return rep
