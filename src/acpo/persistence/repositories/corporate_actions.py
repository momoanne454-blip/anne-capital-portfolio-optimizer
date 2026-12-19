from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from acpo.core.enums import CorporateActionType, ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import CorporateAction
from acpo.persistence.db import Database


class CorporateActionRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert_many(self, items: Iterable[CorporateAction]) -> int:
        rows = [(a.symbol, a.effective_date.isoformat(), a.action_type.value, a.ratio, a.notes,
                 a.source_id, a.status.value) for a in items]
        try:
            with self.db.transaction() as c:
                c.executemany(
                    "INSERT INTO corporate_action(symbol, effective_date, action_type, ratio, "
                    "notes, source_id, status) VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(symbol, effective_date, action_type) DO UPDATE SET "
                    "ratio=excluded.ratio, notes=excluded.notes, source_id=excluded.source_id, "
                    "status=excluded.status", rows)
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Enregistrement des OST refusé : {exc}") from exc
        return len(rows)

    def find(self, symbol: str | None = None, usable_only: bool = True) -> list[CorporateAction]:
        sql = "SELECT * FROM corporate_action WHERE 1=1"
        p: list[object] = []
        if symbol is not None:
            sql += " AND symbol = ?"
            p.append(symbol)
        if usable_only:
            sql += " AND status IN ('valide', 'corrige', 'estime')"
        rows = self.db.conn.execute(sql + " ORDER BY symbol, effective_date", p)
        return [CorporateAction(r["symbol"], date.fromisoformat(r["effective_date"]),
                                CorporateActionType(r["action_type"]), r["source_id"],
                                r["ratio"], r["notes"], ValidationStatus(r["status"]))
                for r in rows]
