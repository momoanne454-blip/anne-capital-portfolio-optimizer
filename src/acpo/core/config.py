"""Paramètres utilisateur d'ACPO, persistés en JSON.

Principe : aucun paramètre financier (taux sans risque, barème de frais,
limite de variation) ne reçoit de valeur arbitraire. Tant qu'il n'est pas
renseigné avec sa source, il vaut ``None`` et les calculs qui en dépendent
refusent de s'exécuter (``ConfigurationError``) ou le signalent explicitement.

Les seuils méthodologiques (nombre minimal d'observations, seuil d'ancienneté
des données…) ont des valeurs par défaut documentées et modifiables.
"""

from __future__ import annotations

import json
import logging
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, TypeVar

from acpo.core.enums import DataMode
from acpo.core.errors import ConfigurationError

log = logging.getLogger(__name__)

SETTINGS_VERSION = 1


@dataclass(frozen=True, slots=True)
class RiskFreeRate:
    """Taux sans risque annuel (décimal : 0,05 = 5 %), daté et sourcé."""

    annual_rate: float | None = None
    as_of: date | None = None
    source: str = ""          # ex. « Rendement UMOA-Titres 1 an, adjudication du … »

    @property
    def is_set(self) -> bool:
        return self.annual_rate is not None

    def issues(self) -> list[str]:
        if self.annual_rate is None:
            return []
        out: list[str] = []
        if not math.isfinite(self.annual_rate) or not -0.05 <= self.annual_rate <= 0.5:
            out.append("Taux sans risque hors de l'intervalle plausible [-5 % ; 50 %].")
        if not self.source.strip():
            out.append("Le taux sans risque doit être accompagné de sa source.")
        if self.as_of is None:
            out.append("Le taux sans risque doit être daté.")
        return out


@dataclass(frozen=True, slots=True)
class TransactionCosts:
    """Barème de coûts de transaction (taux décimaux appliqués au montant négocié).

    Tous les champs sont ``None`` par défaut : les barèmes varient selon la SGI
    et la réglementation en vigueur et doivent être saisis par l'utilisateur.
    """

    brokerage_rate: float | None = None        # commission SGI
    exchange_fee_rate: float | None = None     # commission BRVM
    depository_fee_rate: float | None = None   # commission DC/BR
    tax_rate: float | None = None              # taxes sur commissions (TVA/TOB…)
    minimum_fee: float | None = None           # frais minimum par ordre, FCFA
    source: str = ""

    @property
    def is_set(self) -> bool:
        return any(v is not None for v in (self.brokerage_rate, self.exchange_fee_rate,
                                            self.depository_fee_rate, self.tax_rate))

    def total_rate(self) -> float:
        """Taux global proportionnel ; les taxes s'appliquent aux commissions."""
        base = sum(v or 0.0 for v in (self.brokerage_rate, self.exchange_fee_rate,
                                       self.depository_fee_rate))
        return base * (1.0 + (self.tax_rate or 0.0))

    def issues(self) -> list[str]:
        out: list[str] = []
        for f in ("brokerage_rate", "exchange_fee_rate", "depository_fee_rate", "tax_rate"):
            v = getattr(self, f)
            if v is not None and (not math.isfinite(v) or not 0.0 <= v < 0.2):
                out.append(f"Taux de frais « {f} » hors de l'intervalle [0 ; 20 %[.")
        if self.minimum_fee is not None and self.minimum_fee < 0:
            out.append("Les frais minimum ne peuvent pas être négatifs.")
        if self.is_set and not self.source.strip():
            out.append("Le barème de frais doit être accompagné de sa source.")
        return out


@dataclass(frozen=True, slots=True)
class MarketRules:
    """Règles de marché paramétrables (à renseigner selon le règlement en vigueur)."""

    daily_price_limit: float | None = None   # limite de variation journalière (décimal)
    source: str = ""

    def issues(self) -> list[str]:
        v = self.daily_price_limit
        if v is not None and (not math.isfinite(v) or not 0.0 < v < 1.0):
            return ["Limite de variation journalière hors de l'intervalle ]0 ; 100 %[."]
        return []


@dataclass(frozen=True, slots=True)
class DataQualityRules:
    """Seuils méthodologiques de qualité des données (valeurs par défaut modifiables)."""

    stale_after_days: int = 7               # au-delà : donnée signalée « ancienne »
    min_observations: int = 52              # minimum pour estimer moyenne/volatilité
    min_common_observations: int = 52       # minimum commun pour une covariance
    max_missing_ratio: float = 0.20         # au-delà : titre exclu, motif tracé
    outlier_mad_threshold: float = 8.0      # seuil MAD robuste pour signaler un rendement

    def issues(self) -> list[str]:
        out: list[str] = []
        if self.stale_after_days < 1:
            out.append("Le seuil d'ancienneté doit être d'au moins 1 jour.")
        if self.min_observations < 10:
            out.append("Le nombre minimal d'observations doit être d'au moins 10.")
        if self.min_common_observations < 10:
            out.append("Le nombre minimal d'observations communes doit être d'au moins 10.")
        if not 0.0 <= self.max_missing_ratio < 1.0:
            out.append("Le ratio maximal de valeurs manquantes doit être dans [0 ; 1[.")
        if self.outlier_mad_threshold <= 0:
            out.append("Le seuil de détection des valeurs aberrantes doit être positif.")
        return out


@dataclass(frozen=True, slots=True)
class Settings:
    risk_free: RiskFreeRate = field(default_factory=RiskFreeRate)
    costs: TransactionCosts = field(default_factory=TransactionCosts)
    market: MarketRules = field(default_factory=MarketRules)
    data_quality: DataQualityRules = field(default_factory=DataQualityRules)
    data_mode: DataMode = DataMode.PRODUCTION
    random_seed: int = 20260101             # reproductibilité des simulations
    log_level: str = "INFO"

    def issues(self) -> list[str]:
        out = (self.risk_free.issues() + self.costs.issues() + self.market.issues()
               + self.data_quality.issues())
        if self.log_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            out.append(f"Niveau de journalisation inconnu : {self.log_level}.")
        return out

    def validate(self) -> Settings:
        problems = self.issues()
        if problems:
            raise ConfigurationError("Paramètres invalides :\n" + "\n".join(
                f"  • {p}" for p in problems))
        return self

    def require_risk_free(self) -> float:
        """Taux sans risque, ou erreur explicite s'il n'est pas documenté."""
        rf = self.risk_free
        if rf.annual_rate is None:
            raise ConfigurationError(
                "Taux sans risque non renseigné. Indiquez sa valeur, sa date et sa "
                "source dans Paramètres avant de calculer un ratio de Sharpe."
            )
        problems = rf.issues()
        if problems:
            raise ConfigurationError("Taux sans risque invalide : " + " ".join(problems))
        return rf.annual_rate


# --------------------------------------------------------------------------- sérialisation

def _encode(obj: Any) -> Any:
    if isinstance(obj, date | datetime):
        return obj.isoformat()
    if isinstance(obj, DataMode):
        return obj.value
    if isinstance(obj, dict):
        return {k: _encode(v) for k, v in obj.items()}
    return obj


T = TypeVar("T")


def _decode(cls: type[T], raw: Any) -> T:
    """Reconstruit un dataclass en ignorant les clés inconnues (compatibilité ascendante)."""
    if not isinstance(raw, dict):
        raise ConfigurationError(f"Section de paramètres invalide pour {cls.__name__}.")
    kwargs: dict[str, Any] = {}
    for f in fields(cls):  # type: ignore[arg-type]
        if f.name not in raw:
            continue
        value = raw[f.name]
        default = getattr(cls(), f.name)
        if is_dataclass(default):
            value = _decode(type(default), value)
        elif f.name in ("as_of",) and value is not None:
            value = date.fromisoformat(value)
        elif f.name == "data_mode":
            value = DataMode(value)
        kwargs[f.name] = value
    return cls(**kwargs)


def settings_to_dict(s: Settings) -> dict[str, Any]:
    d = _encode(asdict(s))
    d["_version"] = SETTINGS_VERSION
    return d  # type: ignore[no-any-return]


def settings_from_dict(d: dict[str, Any]) -> Settings:
    version = d.get("_version", SETTINGS_VERSION)
    if version > SETTINGS_VERSION:
        raise ConfigurationError(
            f"Fichier de paramètres créé par une version plus récente (v{version}).")
    try:
        return _decode(Settings, d)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(f"Fichier de paramètres invalide : {exc}") from exc


class SettingsStore:
    """Lecture / écriture atomique des paramètres."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> Settings:
        if not self.path.exists():
            return Settings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return settings_from_dict(raw).validate()
        except (json.JSONDecodeError, ConfigurationError, UnicodeDecodeError) as exc:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            quarantine = self.path.with_suffix(f".corrompu-{stamp}.json")
            self.path.replace(quarantine)
            log.warning("Paramètres illisibles (%s) ; fichier mis de côté : %s. "
                        "Paramètres par défaut chargés.", exc, quarantine)
            return Settings()

    def save(self, settings: Settings) -> None:
        settings.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(settings_to_dict(settings), ensure_ascii=False, indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".settings-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


__all__ = [
    "DataQualityRules",
    "MarketRules",
    "RiskFreeRate",
    "Settings",
    "SettingsStore",
    "TransactionCosts",
]
