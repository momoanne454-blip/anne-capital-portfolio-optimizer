from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date
from typing import Any

import pandas as pd

from acpo.core.enums import ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.persistence.db import Database


class IndexRepository:
    """Indices de référence (BRVM Composite, BRVM 30, BRVM Prestige…)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def list_indices(self) -> list[tuple[str, str, str]]:
        return [(r["code"], r["name"], r["notes"]) for r in
                self.db.conn.execute("SELECT * FROM market_index ORDER BY code")]

    def upsert_values(self, index_code: str,
                      values: Iterable[tuple[date, float, str, ValidationStatus]],
                      batch_id: int | None = None) -> int:
        rows = [(index_code, d.isoformat(), v, src, st.value, batch_id)
                for d, v, src, st in values]
        try:
            with self.db.transaction() as c:
                c.executemany(
                    "INSERT INTO index_obs(index_code, obs_date, value, source_id, status, "
                    "batch_id) VALUES (?,?,?,?,?,?) ON CONFLICT(index_code, obs_date) DO UPDATE "
                    "SET value=excluded.value, source_id=excluded.source_id, "
                    "status=excluded.status, batch_id=excluded.batch_id", rows)
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Enregistrement de l'indice {index_code} refusé : {exc}") \
                from exc
        return len(rows)

    def series(self, index_code: str, start: date | None = None,
               end: date | None = None) -> pd.Series:
        sql = ("SELECT obs_date, value FROM index_obs WHERE index_code = ? "
               "AND status IN ('valide', 'corrige', 'estime')")
        p: list[Any] = [index_code]
        if start is not None:
            sql += " AND obs_date >= ?"
            p.append(start.isoformat())
        if end is not None:
            sql += " AND obs_date <= ?"
            p.append(end.isoformat())
        df = pd.read_sql_query(sql + " ORDER BY obs_date", self.db.conn, params=p)
        s = pd.Series(df["value"].to_numpy(dtype=float),
                      index=pd.DatetimeIndex(pd.to_datetime(df["obs_date"]), name="date"),
                      name=index_code)
        return s

    def coverage(self, index_code: str) -> tuple[date | None, date | None, int]:
        """Première date, dernière date et nombre d'observations utilisables."""
        r = self.db.conn.execute(
            "SELECT MIN(obs_date), MAX(obs_date), COUNT(*) FROM index_obs WHERE index_code=? "
            "AND status IN ('valide', 'corrige', 'estime')", (index_code,)).fetchone()
        return (None if r[0] is None else date.fromisoformat(r[0]),
                None if r[1] is None else date.fromisoformat(r[1]), int(r[2]))
