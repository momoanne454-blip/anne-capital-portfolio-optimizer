"""Hiérarchie d'exceptions métier d'ACPO.

Tous les messages destinés à l'utilisateur sont rédigés en français.
"""

from __future__ import annotations

from collections.abc import Sequence


class ACPOError(Exception):
    """Exception de base d'ACPO."""


class ConfigurationError(ACPOError):
    """Paramètre manquant, invalide ou non documenté."""


class DataValidationError(ACPOError):
    """Donnée de marché invalide (valeur, date, cohérence)."""


class DataImportError(ACPOError):
    """Fichier d'import illisible, malformé ou dangereux."""


class InsufficientDataError(ACPOError):
    """Nombre d'observations insuffisant pour un calcul fiable."""

    def __init__(self, message: str, *, available: int | None = None,
                 required: int | None = None) -> None:
        super().__init__(message)
        self.available = available
        self.required = required


class PersistenceError(ACPOError):
    """Erreur d'accès ou d'intégrité de la base de données."""


class NumericalError(ACPOError):
    """Problème numérique (matrice singulière, mal conditionnée, non SDP…)."""


class IllConditionedMatrixError(NumericalError):
    def __init__(self, message: str, *, condition_number: float | None = None) -> None:
        super().__init__(message)
        self.condition_number = condition_number


class OptimizationError(ACPOError):
    """Échec d'optimisation."""


class InfeasibleProblemError(OptimizationError):
    """Contraintes incompatibles ; ``reasons`` explique pourquoi en français."""

    def __init__(self, message: str, reasons: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.reasons: tuple[str, ...] = tuple(reasons)

    def __str__(self) -> str:
        base = super().__str__()
        if not self.reasons:
            return base
        return base + "\n" + "\n".join(f"  • {r}" for r in self.reasons)


class SolverConvergenceError(OptimizationError):
    """Le solveur n'a pas convergé vers une solution fiable."""
