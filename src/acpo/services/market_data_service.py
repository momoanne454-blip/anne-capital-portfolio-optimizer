"""Orchestration de l'alimentation en données de marché.

Toutes les entrées (fichier, saisie manuelle, connecteur BRVM) passent par la
même validation (:mod:`acpo.data.validation`) et sont tracées par lot d'import.
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from acpo.core.config import Settings
from acpo.core.enums import ValidationStatus
from acpo.core.models import DataSource, Security
from acpo.data.connectors import brvm_site
from acpo.data.connectors.base import Fetcher
from acpo.data.importers.prices import RawPriceRow, parse_price_file
from acpo.data.validation import PriceValidationReport, ValidationRules, validate_price_rows
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    ImportBatchRepository,
    IndexRepository,
    PriceRepository,
    SecurityRepository,
    SnapshotRepository,
    SnapshotRow,
    SourceRepository,
)

log = logging.getLogger(__name__)
MANUAL_SOURCE = DataSource("saisie-manuelle", "Saisie manuelle par l'analyste", "saisie")


@dataclass(slots=True)
class ImportReport:
    batch_id: int
    layout: str
    validation: PriceValidationReport
    stored: int
    already_imported: bool
    structure_errors: list[str] = field(default_factory=list)
    indices_stored: dict[str, int] = field(default_factory=dict)
    index_rejected: list[str] = field(default_factory=list)

    def summary(self) -> str:
        head = f"Lot n° {self.batch_id} ({self.layout}) : " + self.validation.summary()
        if self.indices_stored:
            head += " Indices : " + ", ".join(f"{c} ({n} valeurs)"
                                              for c, n in self.indices_stored.items()) + "."
        if self.index_rejected:
            head += f" {len(self.index_rejected)} valeur(s) d'indice rejetée(s)."
        if self.already_imported:
            head += " Attention : ce fichier avait déjà été importé."
        return head


def _rules(settings: Settings) -> ValidationRules:
    return ValidationRules(daily_price_limit=settings.market.daily_price_limit)


def _previous_closes(db: Database, symbols: set[str],
                     before: dict[str, date]) -> dict[str, tuple[date, float]]:
    out: dict[str, tuple[date, float]] = {}
    for sym in symbols:
        r = db.conn.execute(
            "SELECT obs_date, close FROM price_obs WHERE symbol=? AND obs_date < ? "
            "AND status IN ('valide','corrige','estime') ORDER BY obs_date DESC LIMIT 1",
            (sym, before[sym].isoformat())).fetchone()
        if r is not None:
            out[sym] = (date.fromisoformat(r[0]), float(r[1]))
    return out


def _known_symbols(db: Database) -> set[str]:
    return {s.symbol for s in SecurityRepository(db).find()}


def _validate_and_store(db: Database, rows: list[RawPriceRow], source_id: str, batch_id: int,
                        settings: Settings, today: date) -> tuple[PriceValidationReport, int]:
    known = _known_symbols(db)
    first: dict[str, date] = {}
    pre = validate_price_rows(rows, source_id=source_id, known_symbols=known, today=today,
                              rules=_rules(settings))
    for o in pre.accepted:
        first[o.symbol] = min(first.get(o.symbol, o.obs_date), o.obs_date)
    prev = _previous_closes(db, set(first), first)
    rep = validate_price_rows(rows, source_id=source_id, known_symbols=known, today=today,
                              previous_close=prev, rules=_rules(settings))
    stored = PriceRepository(db).upsert_many(rep.accepted, batch_id) if rep.accepted else 0
    return rep, stored


def _report_json(rep: PriceValidationReport, extra: dict[str, object] | None = None) -> str:
    payload: dict[str, object] = {
        "rejets": [str(i) for i in rep.rejected],
        "avertissements": [str(i) for i in rep.warnings],
        "doublons_fusionnes": rep.duplicates_merged,
    }
    payload.update(extra or {})
    return json.dumps(payload, ensure_ascii=False)


def import_price_file(db: Database, path: Path, *, source_name: str, settings: Settings,
                      today: date, source_url: str | None = None,
                      sheet: str | None = None) -> ImportReport:
    """Importe un fichier d'historique (CSV/XLSX). Les lignes rejetées ne sont pas stockées."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    parsed = parse_price_file(path, sheet)
    sources, batches = SourceRepository(db), ImportBatchRepository(db)
    already = bool(batches.find_by_hash(digest))
    source_id = f"fichier:{digest[:12]}"
    sources.upsert(DataSource(source_id, source_name, "fichier", source_url,
                              f"Fichier {path.name}"))
    batch_id = batches.create(source_id, path.name, digest)
    # Les lignes dont le symbole est un indice enregistré (BRVM-C, BRVM-30, BRVM-PRES…)
    # alimentent l'historique de l'indice, avec les mêmes contrôles que les cours.
    idx_repo = IndexRepository(db)
    idx_codes = {c for c, _, _ in idx_repo.list_indices()}
    idx_rows = [r for r in parsed.rows if str(r.symbol).strip().upper() in idx_codes]
    px_rows = [r for r in parsed.rows if str(r.symbol).strip().upper() not in idx_codes]
    rep, stored = _validate_and_store(db, px_rows, source_id, batch_id, settings, today)
    idx_stored: dict[str, int] = {}
    idx_rejected: list[str] = []
    if idx_rows:
        irep = validate_price_rows(idx_rows, source_id=source_id, known_symbols=idx_codes,
                                   today=today, rules=ValidationRules())
        idx_rejected = [str(i) for i in irep.rejected]
        by_code: dict[str, list[tuple[date, float, str, ValidationStatus]]] = {}
        for o in irep.accepted:
            by_code.setdefault(o.symbol, []).append((o.obs_date, o.close, source_id, o.status))
        for code, vals in by_code.items():
            idx_stored[code] = idx_repo.upsert_values(code, vals, batch_id)
    batches.finalize(batch_id, read=len(parsed.rows),
                     accepted=len(rep.accepted) + sum(idx_stored.values()),
                     rejected=len(rep.rejected) + len(idx_rejected),
                     report=_report_json(rep, {"indices": idx_stored,
                                               "rejets_indices": idx_rejected}))
    log.info("Import %s : %s", path.name, rep.summary())
    return ImportReport(batch_id, parsed.layout, rep, stored, already, parsed.errors,
                        idx_stored, idx_rejected)


def add_manual_prices(db: Database, rows: list[RawPriceRow], *, settings: Settings,
                      today: date, comment: str = "") -> ImportReport:
    """Saisie manuelle : mêmes contrôles qu'un import de fichier."""
    SourceRepository(db).upsert(MANUAL_SOURCE)
    batches = ImportBatchRepository(db)
    batch_id = batches.create(MANUAL_SOURCE.source_id, None, None)
    rep, stored = _validate_and_store(db, rows, MANUAL_SOURCE.source_id, batch_id, settings,
                                      today)
    batches.finalize(batch_id, read=len(rows), accepted=len(rep.accepted),
                     rejected=len(rep.rejected), report=_report_json(rep, {"commentaire": comment}))
    return ImportReport(batch_id, "saisie", rep, stored, False)


@dataclass(slots=True)
class BrvmSyncReport:
    session_date: date
    batch_id: int
    new_securities: list[str] = field(default_factory=list)
    changed_securities: list[str] = field(default_factory=list)
    missing_from_site: list[str] = field(default_factory=list)
    prices: PriceValidationReport | None = None
    indices_stored: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def summary(self) -> str:
        parts = [f"Séance BRVM du {self.session_date.strftime('%d/%m/%Y')}"]
        if self.new_securities:
            parts.append(f"{len(self.new_securities)} nouveau(x) titre(s)")
        if self.changed_securities:
            parts.append(f"{len(self.changed_securities)} titre(s) modifié(s) — à revalider")
        if self.missing_from_site:
            parts.append(f"{len(self.missing_from_site)} titre(s) absent(s) du site")
        if self.prices is not None:
            parts.append(self.prices.summary())
        return " ; ".join(parts)


def sync_brvm(db: Database, *, settings: Settings, today: date,
              fetch: Fetcher | None = None) -> BrvmSyncReport:
    """Synchronise le référentiel, les cours et les indices de la dernière séance BRVM."""
    snap = brvm_site.fetch_snapshot(fetch)
    sources, batches = SourceRepository(db), ImportBatchRepository(db)
    sources.upsert(DataSource(brvm_site.SOURCE_ID, brvm_site.SOURCE_NAME, "connecteur",
                              brvm_site.BASE_URL + brvm_site.QUOTES_PATH))
    batch_id = batches.create(brvm_site.SOURCE_ID,
                              f"brvm.org séance {snap.session_date.isoformat()}", None)
    report = BrvmSyncReport(snap.session_date, batch_id, warnings=list(snap.warnings))

    sec_repo = SecurityRepository(db)
    site_secs = snap.securities()
    with db.transaction():
        for s in site_secs:
            existing = sec_repo.get(s.symbol)
            if existing is None:
                sec_repo.upsert(s, brvm_site.SOURCE_ID)
                report.new_securities.append(s.symbol)
            elif (existing.name, existing.country, existing.sector) != (s.name, s.country,
                                                                        s.sector):
                updated = Security(s.symbol, s.name, s.country, s.sector, existing.isin,
                                   existing.listing_date, existing.delisting_date,
                                   ValidationStatus.RAW)
                sec_repo.upsert(updated, brvm_site.SOURCE_ID,
                                notes=f"Modifié par la synchronisation du "
                                      f"{snap.session_date.isoformat()} (ancien nom : "
                                      f"{existing.name}).")
                report.changed_securities.append(s.symbol)
    site_symbols = {s.symbol for s in site_secs}
    report.missing_from_site = [s.symbol for s in sec_repo.find(as_of=snap.session_date)
                                if s.symbol not in site_symbols]
    for sym in report.missing_from_site:
        report.warnings.append(f"{sym} n'apparaît plus sur le site BRVM : radiation ou "
                               "suspension à vérifier (aucune modification automatique).")

    # Contrôle croisé : le « cours veille » publié doit égaler le dernier cours en base.
    for q in snap.quotes:
        if q.previous_close is None:
            continue
        r = db.conn.execute(
            "SELECT obs_date, close FROM price_obs WHERE symbol=? AND obs_date < ? "
            "ORDER BY obs_date DESC LIMIT 1",
            (q.symbol, snap.session_date.isoformat())).fetchone()
        if r is not None and abs(float(r[1]) - q.previous_close) > 1e-6:
            report.warnings.append(
                f"{q.symbol} : cours veille publié {q.previous_close:,.0f} ≠ dernier cours en "
                f"base {float(r[1]):,.0f} ({r[0]}).".replace(",", " "))

    rows = [RawPriceRow(i + 1, o.symbol, o.obs_date, o.close, o.open, None, None, o.volume,
                        None) for i, o in enumerate(snap.price_observations())]
    rep, stored = _validate_and_store(db, rows, brvm_site.SOURCE_ID, batch_id, settings, today)
    report.prices = rep
    report.warnings += [w for w in snap.warnings if w not in report.warnings]

    idx_repo = IndexRepository(db)
    known_idx = {c for c, _, _ in idx_repo.list_indices()}
    for code, value in snap.indices.items():
        if code in known_idx:
            idx_repo.upsert_values(code, [(snap.session_date, value, brvm_site.SOURCE_ID,
                                           ValidationStatus.VALIDATED)], batch_id)
            report.indices_stored.append(code)
    src = brvm_site.SOURCE_ID
    snap_rows = [SnapshotRow(snap.session_date, "action", q.symbol, q.name, q.close,
                             q.previous_close, q.change_pct, q.volume, src) for q in snap.quotes]
    snap_rows += [SnapshotRow(snap.session_date, "indice", code, code, value, None,
                              snap.index_changes.get(code), None, src)
                  for code, value in snap.indices.items()]
    snap_rows += [SnapshotRow(snap.session_date, "marche", code, code, value, None, None, None,
                              src) for code, value in snap.market_stats.items()]
    SnapshotRepository(db).upsert_many(snap_rows)
    batches.finalize(batch_id, read=len(rows), accepted=len(rep.accepted),
                     rejected=len(rep.rejected),
                     report=_report_json(rep, {"avertissements_synchro": report.warnings}))
    log.info("Synchronisation BRVM : %s (%d cours enregistrés)", report.summary(), stored)
    return report
