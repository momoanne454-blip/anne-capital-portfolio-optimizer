"""Modèles de domaine (objets immuables, validés à la construction).

Aucune valeur de marché n'est fournie par défaut : chaque observation porte
obligatoirement une date, une source et un statut de validation.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from acpo.core.enums import (
    CorporateActionType,
    Country,
    Sector,
    ValidationStatus,
)
from acpo.core.errors import DataValidationError

SourceKind = Literal["fichier", "saisie", "connecteur", "demo", "referentiel"]

_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_SYMBOL_RE = re.compile(r"^[A-Z0-9.\-]{1,12}$")


def isin_is_valid(isin: str) -> bool:
    """Vérifie le format et la clé de contrôle (Luhn, norme ISO 6166) d'un ISIN."""
    if not _ISIN_RE.match(isin):
        return False
    digits = "".join(str(int(c, 36)) for c in isin)   # A=10 … Z=35
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _check_finite(name: str, value: float | None, *, positive: bool = False,
                  non_negative: bool = False) -> None:
    if value is None:
        return
    if not math.isfinite(value):
        raise DataValidationError(f"{name} : valeur non finie ({value}).")
    if positive and value <= 0:
        raise DataValidationError(f"{name} doit être strictement positif (reçu {value}).")
    if non_negative and value < 0:
        raise DataValidationError(f"{name} ne peut pas être négatif (reçu {value}).")


@dataclass(frozen=True, slots=True)
class DataSource:
    """Origine d'une donnée (fichier importé, saisie manuelle, connecteur…)."""

    source_id: str
    name: str
    kind: SourceKind
    url: str | None = None
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise DataValidationError("Identifiant de source vide.")
        if not self.name.strip():
            raise DataValidationError("Nom de source vide.")


@dataclass(frozen=True, slots=True)
class Security:
    """Titre coté à la BRVM (métadonnées de référentiel uniquement)."""

    symbol: str
    name: str
    country: Country
    sector: Sector | None = None
    isin: str | None = None
    listing_date: date | None = None
    delisting_date: date | None = None
    status: ValidationStatus = ValidationStatus.RAW

    def __post_init__(self) -> None:
        if not _SYMBOL_RE.match(self.symbol):
            raise DataValidationError(
                f"Symbole boursier invalide : « {self.symbol} » "
                "(majuscules, chiffres, « . » ou « - », 12 caractères max)."
            )
        if not self.name.strip():
            raise DataValidationError(f"Nom de société vide pour {self.symbol}.")
        if self.isin is not None and not isin_is_valid(self.isin):
            raise DataValidationError(f"ISIN invalide pour {self.symbol} : {self.isin}.")
        if (self.listing_date and self.delisting_date
                and self.delisting_date < self.listing_date):
            raise DataValidationError(
                f"{self.symbol} : date de radiation antérieure à la date d'introduction."
            )

    def is_listed_on(self, d: date) -> bool:
        """Titre coté à la date ``d`` (utile contre le biais de survivance)."""
        if self.listing_date and d < self.listing_date:
            return False
        return not (self.delisting_date and d >= self.delisting_date)


@dataclass(frozen=True, slots=True)
class PriceObservation:
    """Observation de cours d'une séance, en FCFA."""

    symbol: str
    obs_date: date
    close: float
    source_id: str
    status: ValidationStatus = ValidationStatus.RAW
    open: float | None = None
    high: float | None = None
    low: float | None = None
    volume: float | None = None          # nombre de titres échangés
    value_traded: float | None = None    # valeur échangée en FCFA

    def __post_init__(self) -> None:
        label = f"{self.symbol} {self.obs_date.isoformat()}"
        for name, val in (("cours de clôture", self.close), ("ouverture", self.open),
                          ("plus haut", self.high), ("plus bas", self.low)):
            _check_finite(f"{label} — {name}", val, positive=True)
        _check_finite(f"{label} — volume", self.volume, non_negative=True)
        _check_finite(f"{label} — valeur échangée", self.value_traded, non_negative=True)
        if self.high is not None and self.low is not None and self.high < self.low:
            raise DataValidationError(f"{label} : plus haut < plus bas.")
        if self.high is not None and self.close > self.high * (1 + 1e-9):
            raise DataValidationError(f"{label} : clôture supérieure au plus haut.")
        if self.low is not None and self.close < self.low * (1 - 1e-9):
            raise DataValidationError(f"{label} : clôture inférieure au plus bas.")
        if not self.source_id.strip():
            raise DataValidationError(f"{label} : source manquante.")

    @property
    def traded(self) -> bool | None:
        """Séance avec transactions ? ``None`` si le volume est inconnu."""
        return None if self.volume is None else self.volume > 0


@dataclass(frozen=True, slots=True)
class Dividend:
    """Dividende par action, en FCFA."""

    symbol: str
    ex_date: date
    gross_amount: float
    source_id: str
    net_amount: float | None = None
    payment_date: date | None = None
    fiscal_year: int | None = None
    status: ValidationStatus = ValidationStatus.RAW

    def __post_init__(self) -> None:
        label = f"Dividende {self.symbol} {self.ex_date.isoformat()}"
        _check_finite(f"{label} — montant brut", self.gross_amount, positive=True)
        _check_finite(f"{label} — montant net", self.net_amount, positive=True)
        if self.net_amount is not None and self.net_amount > self.gross_amount * (1 + 1e-9):
            raise DataValidationError(f"{label} : montant net supérieur au montant brut.")
        if self.payment_date is not None and self.payment_date < self.ex_date:
            raise DataValidationError(f"{label} : date de paiement antérieure à la date ex.")
        if not self.source_id.strip():
            raise DataValidationError(f"{label} : source manquante.")


_RATIO_ACTIONS = {
    CorporateActionType.SPLIT,
    CorporateActionType.REVERSE_SPLIT,
    CorporateActionType.BONUS_ISSUE,
}


@dataclass(frozen=True, slots=True)
class CorporateAction:
    """Opération sur titre.

    ``ratio`` = nombre d'actions après l'opération pour une action avant
    (ex. fractionnement 1:10 → 10 ; regroupement 10:1 → 0,1).
    """

    symbol: str
    effective_date: date
    action_type: CorporateActionType
    source_id: str
    ratio: float | None = None
    notes: str = ""
    status: ValidationStatus = ValidationStatus.RAW

    def __post_init__(self) -> None:
        label = f"OST {self.symbol} {self.effective_date.isoformat()}"
        if self.action_type in _RATIO_ACTIONS:
            if self.ratio is None:
                raise DataValidationError(
                    f"{label} : ratio obligatoire pour {self.action_type.value}.")
            _check_finite(f"{label} — ratio", self.ratio, positive=True)
            if self.action_type is CorporateActionType.SPLIT and self.ratio <= 1:
                raise DataValidationError(f"{label} : un fractionnement exige un ratio > 1.")
            if self.action_type is CorporateActionType.REVERSE_SPLIT and self.ratio >= 1:
                raise DataValidationError(f"{label} : un regroupement exige un ratio < 1.")
        if not self.source_id.strip():
            raise DataValidationError(f"{label} : source manquante.")


@dataclass(frozen=True, slots=True)
class Provenance:
    """Métadonnées de traçabilité attachées à tout résultat de calcul."""

    start: date | None
    end: date | None
    n_observations: int
    frequency: str
    excluded: dict[str, str] = field(default_factory=dict)   # symbole -> motif
    parameters: dict[str, object] = field(default_factory=dict)
    software_version: str = ""
