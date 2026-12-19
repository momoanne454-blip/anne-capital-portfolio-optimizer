"""Énumérations du domaine."""

from __future__ import annotations

from enum import StrEnum, unique


@unique
class Frequency(StrEnum):
    """Fréquence d'une série de cours ou de rendements."""

    DAILY = "J"
    WEEKLY = "S"
    MONTHLY = "M"

    @property
    def label(self) -> str:
        return {"J": "Journalière", "S": "Hebdomadaire", "M": "Mensuelle"}[self.value]

    @property
    def nominal_periods_per_year(self) -> int | None:
        """Nombre conventionnel de périodes par an.

        Pour la fréquence journalière, renvoie ``None`` : le nombre de séances
        annuelles doit être estimé à partir du calendrier de cotation observé
        (cf. ``acpo.quant.returns``), et non supposé égal à 252.
        """
        return {"J": None, "S": 52, "M": 12}[self.value]


@unique
class ReturnType(StrEnum):
    SIMPLE = "simple"   # R(t) = P(t)/P(t-1) - 1
    LOG = "log"         # r(t) = ln(P(t)/P(t-1))


@unique
class ValidationStatus(StrEnum):
    """Statut de validation d'une observation de marché."""

    RAW = "brut"            # importée, non encore contrôlée
    VALIDATED = "valide"    # contrôles passés
    CORRECTED = "corrige"   # corrigée manuellement (avec justification)
    ESTIMATED = "estime"    # valeur estimée (interpolation, etc.) — signalée partout
    REJECTED = "rejete"     # exclue des calculs

    @property
    def usable(self) -> bool:
        """Observation utilisable dans les calculs."""
        return self in (
            ValidationStatus.VALIDATED,
            ValidationStatus.CORRECTED,
            ValidationStatus.ESTIMATED,
        )


@unique
class SolverStatus(StrEnum):
    """Statut d'une optimisation après vérification a posteriori."""

    OPTIMAL = "optimal"
    OPTIMAL_INACCURATE = "optimal_imprecis"
    INFEASIBLE = "irrealisable"
    UNBOUNDED = "non_borne"
    NOT_CONVERGED = "non_converge"
    CONSTRAINTS_VIOLATED = "contraintes_violees"
    HEURISTIC = "heuristique"   # solution réalisable sans garantie d'optimalité
    ERROR = "erreur"

    @property
    def is_optimal(self) -> bool:
        """Seul ce statut autorise l'affichage « allocation optimale »."""
        return self is SolverStatus.OPTIMAL

    @property
    def label(self) -> str:
        return {
            "optimal": "Optimal (vérifié)",
            "optimal_imprecis": "Précision insuffisante — non retenu comme optimal",
            "irrealisable": "Problème irréalisable",
            "non_borne": "Problème non borné",
            "non_converge": "Le solveur n'a pas convergé",
            "contraintes_violees": "Contraintes non respectées",
            "heuristique": "Solution heuristique — optimalité non garantie",
            "erreur": "Erreur de calcul",
        }[self.value]


@unique
class DataMode(StrEnum):
    PRODUCTION = "production"
    DEMO = "demo"   # données synthétiques — marquage obligatoire dans l'UI et les rapports


@unique
class Country(StrEnum):
    """États membres de l'UEMOA (codes ISO 3166-1 alpha-2)."""

    BJ = "BJ"
    BF = "BF"
    CI = "CI"
    GW = "GW"
    ML = "ML"
    NE = "NE"
    SN = "SN"
    TG = "TG"

    @property
    def label(self) -> str:
        return {
            "BJ": "Bénin",
            "BF": "Burkina Faso",
            "CI": "Côte d'Ivoire",
            "GW": "Guinée-Bissau",
            "ML": "Mali",
            "NE": "Niger",
            "SN": "Sénégal",
            "TG": "Togo",
        }[self.value]


@unique
class Sector(StrEnum):
    """Secteurs d'activité BRVM.

    Classification sectorielle en vigueur à la BRVM (révision de 2023).
    Le référentiel chargé en base fait foi : cette énumération doit être
    confirmée par rapport à la documentation officielle de la BRVM lors du
    chargement du référentiel (Phase 2).
    """

    CONSUMER_STAPLES = "CB"
    CONSUMER_DISCRETIONARY = "CD"
    ENERGY = "EN"
    INDUSTRIALS = "IN"
    FINANCIALS = "SF"
    UTILITIES = "SP"
    TELECOMS = "TEL"

    @property
    def label(self) -> str:
        return {
            "CB": "Consommation de base",
            "CD": "Consommation discrétionnaire",
            "EN": "Énergie",
            "IN": "Industriels",
            "SF": "Services financiers",
            "SP": "Services publics",
            "TEL": "Télécommunications",
        }[self.value]


@unique
class TransactionType(StrEnum):
    BUY = "achat"
    SELL = "vente"
    DIVIDEND = "dividende"
    DEPOSIT = "apport"
    WITHDRAWAL = "retrait"
    FEE = "frais"


@unique
class CorporateActionType(StrEnum):
    SPLIT = "fractionnement"          # ratio = nouvelles actions / anciennes
    REVERSE_SPLIT = "regroupement"
    BONUS_ISSUE = "attribution_gratuite"
    RIGHTS_ISSUE = "augmentation_capital"
    DELISTING = "radiation"
    SUSPENSION = "suspension"
