from __future__ import annotations

from typing import cast

from acpo.core.errors import PersistenceError
from acpo.core.models import DataSource, SourceKind
from acpo.persistence.db import Database


class SourceRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, src: DataSource) -> None:
        self.db.conn.execute(
            "INSERT INTO data_source(source_id, name, kind, url, notes) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(source_id) DO UPDATE SET name = excluded.name, kind = excluded.kind, "
            "url = excluded.url, notes = excluded.notes",
            (src.source_id, src.name, src.kind, src.url, src.notes))

    def get(self, source_id: str) -> DataSource | None:
        r = self.db.conn.execute("SELECT * FROM data_source WHERE source_id = ?",
                                 (source_id,)).fetchone()
        if r is None:
            return None
        return DataSource(r["source_id"], r["name"], cast(SourceKind, r["kind"]), r["url"],
                          r["notes"])

    def require(self, source_id: str) -> DataSource:
        src = self.get(source_id)
        if src is None:
            raise PersistenceError(f"Source de données inconnue : {source_id}")
        return src

    def find(self) -> list[DataSource]:
        rows = self.db.conn.execute("SELECT source_id FROM data_source ORDER BY source_id")
        return [self.require(r[0]) for r in rows.fetchall()]
