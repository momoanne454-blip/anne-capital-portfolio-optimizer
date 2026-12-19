"""Chargement du référentiel des sociétés cotées en base, avec traçabilité."""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from acpo.core.models import DataSource
from acpo.data.referential import ReferentialParseResult, parse_referential_csv, read_text_safely
from acpo.persistence.db import Database
from acpo.persistence.repositories import (
    ImportBatchRepository,
    SecurityRepository,
    SourceRepository,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ReferentialLoadReport:
    batch_id: int
    rows_read: int
    accepted: int
    rejected: int
    errors: tuple[str, ...]
    already_imported: bool


def load_referential(db: Database, path: Path, *, source_name: str, source_url: str | None,
                     as_of: date, strict: bool = True) -> ReferentialLoadReport:
    """Importe un fichier de référentiel.

    ``strict`` : si une seule ligne est invalide, rien n'est enregistré (le lot
    est tracé avec ses erreurs). Sinon, les lignes valides sont chargées.
    """
    text = read_text_safely(path)
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    sources, batches = SourceRepository(db), ImportBatchRepository(db)
    already = bool(batches.find_by_hash(sha))
    source_id = f"referentiel:{sha[:12]}"
    note = f"Référentiel à la date du {as_of.isoformat()} — fichier {path.name}"
    sources.upsert(DataSource(source_id, source_name, "referentiel", source_url, note))
    batch_id = batches.create(source_id, path.name, sha)
    parsed: ReferentialParseResult = parse_referential_csv(text)
    accepted = 0
    if parsed.ok or not strict:
        accepted = SecurityRepository(db).upsert_many(parsed.securities, source_id)
    report = json.dumps({"erreurs": parsed.errors, "strict": strict}, ensure_ascii=False)
    rejected = parsed.rows_read - accepted
    batches.finalize(batch_id, read=parsed.rows_read, accepted=accepted, rejected=rejected,
                     report=report)
    log.info("Référentiel %s : %d lu(s), %d accepté(s), %d rejeté(s)", path.name,
             parsed.rows_read, accepted, rejected)
    return ReferentialLoadReport(batch_id, parsed.rows_read, accepted, rejected,
                                 tuple(parsed.errors), already)
