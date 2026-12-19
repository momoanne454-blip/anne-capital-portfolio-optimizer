from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from acpo.core.enums import ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import Dividend
from acpo.persistence.db import Database
from acpo.persistence.repositories._common import d2s, s2d


class DividendRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert_many(self, items: Iterable[Dividend], batch_id: int | None = None) -> int:
        rows = [(d.symbol, d.ex_date.isoformat(), d.gross_amount, d.net_amount,
                 d2s(d.payment_date), d.fiscal_year, d.source_id, d.status.value, batch_id)
                for d in items]
        try:
            with self.db.transaction() as c:
                c.executemany(
                    "INSERT INTO dividend(symbol, ex_date, gross_amount, net_amount, payment_date,"
                    " fiscal_year, source_id, status, batch_id) VALUES (?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(symbol, ex_date) DO UPDATE SET gross_amount=excluded.gross_amount,"
                    " net_amount=excluded.net_amount, payment_date=excluded.payment_date, "
                    "fiscal_year=excluded.fiscal_year, source_id=excluded.source_id, "
                    "status=excluded.status, batch_id=excluded.batch_id", rows)
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Enregistrement des dividendes refusé : {exc}") from exc
        return len(rows)

    def find(self, symbol: str | None = None, start: date | None = None,
             end: date | None = None, usable_only: bool = True) -> list[Dividend]:
        sql = "SELECT * FROM dividend WHERE 1=1"
        p: list[object] = []
        if symbol is not None:
            sql += " AND symbol = ?"
            p.append(symbol)
        if start is not None:
            sql += " AND ex_date >= ?"
            p.append(start.isoformat())
        if end is not None:
            sql += " AND ex_date <= ?"
            p.append(end.isoformat())
        if usable_only:
            sql += " AND status IN ('valide', 'corrige', 'estime')"
        rows = self.db.conn.execute(sql + " ORDER BY symbol, ex_date", p)
        return [Dividend(r["symbol"], date.fromisoformat(r["ex_date"]), r["gross_amount"],
                         r["source_id"], r["net_amount"], s2d(r["payment_date"]),
                         r["fiscal_year"], ValidationStatus(r["status"])) for r in rows]
