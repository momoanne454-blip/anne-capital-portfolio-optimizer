from __future__ import annotations

from dataclasses import dataclass

from acpo.persistence.db import Database


@dataclass(frozen=True, slots=True)
class ImportBatch:
    batch_id: int
    source_id: str
    file_name: str | None
    file_sha256: str | None
    imported_at: str
    rows_read: int
    rows_accepted: int
    rows_rejected: int
    report: str


class ImportBatchRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def create(self, source_id: str, file_name: str | None = None,
               file_sha256: str | None = None) -> int:
        cur = self.db.conn.execute(
            "INSERT INTO import_batch(source_id, file_name, file_sha256) VALUES (?, ?, ?)",
            (source_id, file_name, file_sha256))
        assert cur.lastrowid is not None
        return int(cur.lastrowid)

    def finalize(self, batch_id: int, *, read: int, accepted: int, rejected: int,
                 report: str = "") -> None:
        self.db.conn.execute(
            "UPDATE import_batch SET rows_read=?, rows_accepted=?, rows_rejected=?, report=? "
            "WHERE batch_id=?", (read, accepted, rejected, report, batch_id))

    def get(self, batch_id: int) -> ImportBatch | None:
        r = self.db.conn.execute("SELECT * FROM import_batch WHERE batch_id = ?",
                                 (batch_id,)).fetchone()
        return None if r is None else ImportBatch(**dict(r))

    def find_by_hash(self, file_sha256: str) -> list[ImportBatch]:
        rows = self.db.conn.execute("SELECT * FROM import_batch WHERE file_sha256 = ? "
                                    "ORDER BY batch_id", (file_sha256,))
        return [ImportBatch(**dict(r)) for r in rows]

    def find(self) -> list[ImportBatch]:
        rows = self.db.conn.execute("SELECT * FROM import_batch ORDER BY batch_id DESC")
        return [ImportBatch(**dict(r)) for r in rows]
