from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date

from acpo.core.enums import Country, Sector, ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import Security
from acpo.persistence.db import Database
from acpo.persistence.repositories._common import d2s, s2d


def _row_to_security(r: sqlite3.Row) -> Security:
    return Security(
        symbol=r["symbol"], name=r["name"], country=Country(r["country_code"]),
        sector=None if r["sector_code"] is None else Sector(r["sector_code"]),
        isin=r["isin"], listing_date=s2d(r["listing_date"]),
        delisting_date=s2d(r["delisting_date"]), status=ValidationStatus(r["status"]))


class SecurityRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, sec: Security, source_id: str, notes: str = "") -> None:
        try:
            self.db.conn.execute(
                "INSERT INTO security(symbol, name, isin, country_code, sector_code, listing_date,"
                " delisting_date, status, source_id, notes) VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(symbol) DO UPDATE SET name=excluded.name, isin=excluded.isin, "
                "country_code=excluded.country_code, sector_code=excluded.sector_code, "
                "listing_date=excluded.listing_date, delisting_date=excluded.delisting_date, "
                "status=excluded.status, source_id=excluded.source_id, notes=excluded.notes, "
                "updated_at=strftime('%Y-%m-%dT%H:%M:%S','now')",
                (sec.symbol, sec.name, sec.isin, sec.country.value,
                 None if sec.sector is None else sec.sector.value, d2s(sec.listing_date),
                 d2s(sec.delisting_date), sec.status.value, source_id, notes))
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Enregistrement de {sec.symbol} refusé : {exc}") from exc

    def upsert_many(self, items: Iterable[Security], source_id: str) -> int:
        n = 0
        with self.db.transaction():
            for s in items:
                self.upsert(s, source_id)
                n += 1
        return n

    def get(self, symbol: str) -> Security | None:
        r = self.db.conn.execute("SELECT * FROM security WHERE symbol = ?",
                                 (symbol,)).fetchone()
        return None if r is None else _row_to_security(r)

    def find(self, *, as_of: date | None = None, include_rejected: bool = False,
             sector: Sector | None = None, country: Country | None = None) -> list[Security]:
        """Titres du référentiel.

        ``as_of`` : seuls les titres cotés à cette date (introduits et non radiés),
        indispensable pour éviter le biais de survivance dans les backtests.
        """
        sql = "SELECT * FROM security WHERE 1=1"
        params: list[object] = []
        if not include_rejected:
            sql += " AND status <> 'rejete'"
        if sector is not None:
            sql += " AND sector_code = ?"
            params.append(sector.value)
        if country is not None:
            sql += " AND country_code = ?"
            params.append(country.value)
        if as_of is not None:
            sql += (" AND (listing_date IS NULL OR listing_date <= ?)"
                    " AND (delisting_date IS NULL OR delisting_date > ?)")
            params += [as_of.isoformat(), as_of.isoformat()]
        sql += " ORDER BY symbol"
        return [_row_to_security(r) for r in self.db.conn.execute(sql, params)]

    def set_status(self, symbol: str, status: ValidationStatus) -> None:
        cur = self.db.conn.execute("UPDATE security SET status = ?, "
                                   "updated_at = strftime('%Y-%m-%dT%H:%M:%S','now') "
                                   "WHERE symbol = ?", (status.value, symbol))
        if cur.rowcount == 0:
            raise PersistenceError(f"Titre inconnu : {symbol}")

    def count(self) -> int:
        return int(self.db.conn.execute("SELECT COUNT(*) FROM security").fetchone()[0])
