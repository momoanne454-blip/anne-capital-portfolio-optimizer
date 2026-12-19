from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from acpo.persistence.db import Database


@dataclass(frozen=True, slots=True)
class SnapshotRow:
    session_date: date
    kind: str            # « action », « indice » ou « marche »
    code: str
    label: str
    value: float | None
    previous_value: float | None
    change_pct: float | None
    volume: float | None
    source_id: str


class SnapshotRepository:
    """Instantanés de séance tels que publiés par la source (pas de recalcul)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert_many(self, rows: Iterable[SnapshotRow]) -> int:
        data = [(r.session_date.isoformat(), r.kind, r.code, r.label, r.value,
                 r.previous_value, r.change_pct, r.volume, r.source_id) for r in rows]
        with self.db.transaction() as c:
            c.executemany(
                "INSERT INTO market_snapshot(session_date, kind, code, label, value, "
                "previous_value, change_pct, volume, source_id) VALUES (?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(session_date, kind, code) DO UPDATE SET label=excluded.label, "
                "value=excluded.value, previous_value=excluded.previous_value, "
                "change_pct=excluded.change_pct, volume=excluded.volume, "
                "source_id=excluded.source_id", data)
        return len(data)

    def latest_session(self) -> date | None:
        r = self.db.conn.execute("SELECT MAX(session_date) FROM market_snapshot").fetchone()
        return None if r[0] is None else date.fromisoformat(r[0])

    def session(self, session_date: date, kind: str | None = None) -> list[SnapshotRow]:
        sql = "SELECT * FROM market_snapshot WHERE session_date = ?"
        params: list[object] = [session_date.isoformat()]
        if kind is not None:
            sql += " AND kind = ?"
            params.append(kind)
        return [SnapshotRow(date.fromisoformat(r["session_date"]), r["kind"], r["code"],
                            r["label"], r["value"], r["previous_value"], r["change_pct"],
                            r["volume"], r["source_id"])
                for r in self.db.conn.execute(sql + " ORDER BY kind, code", params)]
