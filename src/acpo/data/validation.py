"""Validation métier des lignes de cours importées.

Trois issues possibles pour chaque ligne :

* **rejetée** : erreur bloquante (valeur invalide, titre inconnu, date future,
  doublon contradictoire). La ligne n'est pas enregistrée ; le motif est tracé ;
* **acceptée avec avertissement** : anomalie possible (saut de cours, week-end,
  incohérence volume/valeur…). Enregistrée au statut « brut » : elle est exclue
  des calculs tant qu'un analyste ne l'a pas validée ;
* **validée** : aucun contrôle n'a signalé d'anomalie. Statut « valide ».
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from acpo.core.enums import ValidationStatus
from acpo.core.errors import DataValidationError
from acpo.core.models import PriceObservation
from acpo.data.importers.prices import RawPriceRow
from acpo.data.parsing import parse_date_value, parse_number


@dataclass(frozen=True, slots=True)
class Issue:
    line: int
    symbol: str
    obs_date: date | None
    message: str

    def __str__(self) -> str:
        d = self.obs_date.isoformat() if self.obs_date else "?"
        return f"ligne {self.line} — {self.symbol or '?'} {d} : {self.message}"


@dataclass(slots=True)
class PriceValidationReport:
    accepted: list[PriceObservation] = field(default_factory=list)
    rejected: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    duplicates_merged: int = 0

    @property
    def n_validated(self) -> int:
        return sum(o.status is ValidationStatus.VALIDATED for o in self.accepted)

    @property
    def n_flagged(self) -> int:
        return sum(o.status is ValidationStatus.RAW for o in self.accepted)

    def summary(self) -> str:
        return (f"{len(self.accepted)} ligne(s) acceptée(s) dont {self.n_validated} validée(s) "
                f"et {self.n_flagged} à contrôler ; {len(self.rejected)} rejetée(s) ; "
                f"{self.duplicates_merged} doublon(s) identique(s) fusionné(s).")


@dataclass(frozen=True, slots=True)
class ValidationRules:
    """Paramètres des contrôles (voir ``acpo.core.config``)."""

    daily_price_limit: float | None = None     # limite réglementaire de variation (décimal)
    jump_threshold: float = 0.30               # |variation| au-delà de laquelle on signale
    value_tolerance: float = 0.05              # tolérance sur valeur ≈ volume × cours


def _to_obs(row: RawPriceRow, source_id: str) -> PriceObservation:
    d = parse_date_value(row.date)
    close = parse_number(row.close, allow_empty=False)
    assert close is not None
    return PriceObservation(
        symbol=row.symbol, obs_date=d, close=close, source_id=source_id,
        open=parse_number(row.open), high=parse_number(row.high), low=parse_number(row.low),
        volume=parse_number(row.volume), value_traded=parse_number(row.value))


def validate_price_rows(rows: Iterable[RawPriceRow], *, source_id: str,
                        known_symbols: set[str], today: date,
                        previous_close: Mapping[str, tuple[date, float]] | None = None,
                        rules: ValidationRules | None = None) -> PriceValidationReport:
    """Valide des lignes brutes.

    ``previous_close`` : dernier cours connu en base pour chaque symbole
    (antérieur aux données importées), pour contrôler la première variation.
    """
    rules = rules or ValidationRules()
    rep = PriceValidationReport()
    parsed: dict[tuple[str, date], tuple[int, PriceObservation]] = {}

    for row in rows:
        if not row.symbol:
            rep.rejected.append(Issue(row.line, "", None, "symbole manquant."))
            continue
        try:
            obs = _to_obs(row, source_id)
        except DataValidationError as exc:
            rep.rejected.append(Issue(row.line, row.symbol, None, str(exc)))
            continue
        if obs.symbol not in known_symbols:
            rep.rejected.append(Issue(row.line, obs.symbol, obs.obs_date,
                                      "titre absent du référentiel."))
            continue
        if obs.obs_date > today:
            rep.rejected.append(Issue(row.line, obs.symbol, obs.obs_date, "date future."))
            continue
        key = (obs.symbol, obs.obs_date)
        if key in parsed:
            first_line, first = parsed[key]
            if first == obs:
                rep.duplicates_merged += 1
                continue
            rep.rejected.append(Issue(row.line, obs.symbol, obs.obs_date,
                                      f"doublon contradictoire avec la ligne {first_line}."))
            # La première occurrence est aussi écartée : on ne sait pas laquelle est juste.
            parsed[key] = (first_line, first)
            parsed.setdefault(("__contradictoire__", obs.obs_date), (first_line, first))
            continue
        parsed[key] = (row.line, obs)

    contradictory = {(i.symbol, i.obs_date) for i in rep.rejected
                     if i.message.startswith("doublon contradictoire")}
    by_symbol: dict[str, list[tuple[int, PriceObservation]]] = defaultdict(list)
    for key, (line, obs) in parsed.items():
        if key[0] == "__contradictoire__":
            continue
        if key in contradictory:
            rep.rejected.append(Issue(line, obs.symbol, obs.obs_date,
                                      "doublon contradictoire (première occurrence)."))
            continue
        by_symbol[obs.symbol].append((line, obs))

    prev = previous_close or {}
    for sym, items in by_symbol.items():
        items.sort(key=lambda t: t[1].obs_date)
        last: tuple[date, float] | None = prev.get(sym)
        for line, obs in items:
            flags = _soft_checks(obs, last, rules)
            for msg in flags:
                rep.warnings.append(Issue(line, sym, obs.obs_date, msg))
            status = ValidationStatus.RAW if flags else ValidationStatus.VALIDATED
            rep.accepted.append(_with_status(obs, status))
            if last is None or obs.obs_date > last[0]:
                last = (obs.obs_date, obs.close)
    rep.accepted.sort(key=lambda o: (o.symbol, o.obs_date))
    rep.rejected.sort(key=lambda i: i.line)
    return rep


def _with_status(o: PriceObservation, status: ValidationStatus) -> PriceObservation:
    return PriceObservation(o.symbol, o.obs_date, o.close, o.source_id, status, o.open, o.high,
                            o.low, o.volume, o.value_traded)


def _soft_checks(obs: PriceObservation, last: tuple[date, float] | None,
                 rules: ValidationRules) -> list[str]:
    flags: list[str] = []
    if obs.obs_date.weekday() >= 5:
        flags.append("séance un samedi ou un dimanche.")
    if last is not None and last[0] < obs.obs_date:
        change = obs.close / last[1] - 1.0
        days = (obs.obs_date - last[0]).days
        lim = rules.daily_price_limit
        if lim is not None and days <= 4 and abs(change) > lim * (1 + 1e-6) + 1e-9:
            flags.append(f"variation de {change:+.2%} supérieure à la limite réglementaire "
                         f"de ±{lim:.2%} (dernier cours du {last[0].isoformat()}).")
        elif abs(math.log1p(change)) > math.log1p(rules.jump_threshold):
            flags.append(f"variation inhabituelle de {change:+.2%} depuis le "
                         f"{last[0].isoformat()} : vérifier une éventuelle opération sur titre.")
    if obs.volume is not None and obs.value_traded is not None:
        if obs.volume == 0 and obs.value_traded > 0:
            flags.append("valeur échangée positive avec un volume nul.")
        elif obs.volume > 0:
            lo = obs.low if obs.low is not None else obs.close
            hi = obs.high if obs.high is not None else obs.close
            tol = rules.value_tolerance
            if obs.low is None or obs.high is None:
                tol = max(tol, 0.10)        # prix moyen inconnu : tolérance élargie
            vmin, vmax = obs.volume * lo * (1 - tol), obs.volume * hi * (1 + tol)
            if not vmin <= obs.value_traded <= vmax:
                flags.append("valeur échangée incohérente avec volume × cours.")
    return flags
