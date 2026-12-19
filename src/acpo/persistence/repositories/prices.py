from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd

from acpo.core.enums import ValidationStatus
from acpo.core.errors import PersistenceError
from acpo.core.models import PriceObservation
from acpo.persistence.db import Database
from acpo.persistence.repositories._common import s2d

USABLE = tuple(s.value for s in ValidationStatus if s.usable)
_FIELDS = ("open", "high", "low", "close", "volume", "value_traded")


@dataclass(frozen=True, slots=True)
class FreshnessRow:
    symbol: str
    last_date: date | None
    age_days: int | None
    n_obs: int
    n_estimated: int
    state: str          # « à jour », « ancienne », « manquante »


def _row_to_obs(r: sqlite3.Row) -> PriceObservation:
    return PriceObservation(
        symbol=r["symbol"], obs_date=date.fromisoformat(r["obs_date"]), close=r["close"],
        source_id=r["source_id"], status=ValidationStatus(r["status"]), open=r["open"],
        high=r["high"], low=r["low"], volume=r["volume"], value_traded=r["value_traded"])


class PriceRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert_many(self, obs: Iterable[PriceObservation], batch_id: int | None = None) -> int:
        """Insère ou remplace des cours (l'ancienne valeur est historisée par trigger)."""
        rows = [(o.symbol, o.obs_date.isoformat(), o.open, o.high, o.low, o.close, o.volume,
                 o.value_traded, o.source_id, o.status.value, batch_id) for o in obs]
        try:
            with self.db.transaction() as c:
                c.executemany(
                    "INSERT INTO price_obs(symbol, obs_date, open, high, low, close, volume, "
                    "value_traded, source_id, status, batch_id) VALUES (?,?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(symbol, obs_date) DO UPDATE SET open=excluded.open, "
                    "high=excluded.high, low=excluded.low, close=excluded.close, "
                    "volume=excluded.volume, value_traded=excluded.value_traded, "
                    "source_id=excluded.source_id, status=excluded.status, "
                    "batch_id=excluded.batch_id, updated_at=strftime('%Y-%m-%dT%H:%M:%S','now') "
                    "WHERE excluded.close IS NOT price_obs.close "
                    "OR excluded.open IS NOT price_obs.open OR excluded.high IS NOT price_obs.high "
                    "OR excluded.low IS NOT price_obs.low "
                    "OR excluded.volume IS NOT price_obs.volume "
                    "OR excluded.value_traded IS NOT price_obs.value_traded "
                    "OR excluded.status IS NOT price_obs.status "
                    "OR excluded.source_id IS NOT price_obs.source_id", rows)
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Enregistrement des cours refusé : {exc}") from exc
        return len(rows)

    def get(self, symbol: str, d: date) -> PriceObservation | None:
        r = self.db.conn.execute("SELECT * FROM price_obs WHERE symbol=? AND obs_date=?",
                                 (symbol, d.isoformat())).fetchone()
        return None if r is None else _row_to_obs(r)

    def find(self, symbol: str, start: date | None = None,
             end: date | None = None) -> list[PriceObservation]:
        sql, params = self._range("SELECT * FROM price_obs WHERE symbol = ?", [symbol], start, end)
        return [_row_to_obs(r) for r in self.db.conn.execute(sql + " ORDER BY obs_date", params)]

    def set_status(self, symbol: str, d: date, status: ValidationStatus) -> None:
        cur = self.db.conn.execute("UPDATE price_obs SET status=? WHERE symbol=? AND obs_date=?",
                                   (status.value, symbol, d.isoformat()))
        if cur.rowcount == 0:
            raise PersistenceError(f"Aucun cours pour {symbol} au {d.isoformat()}.")

    def delete(self, symbol: str, d: date) -> bool:
        cur = self.db.conn.execute("DELETE FROM price_obs WHERE symbol=? AND obs_date=?",
                                   (symbol, d.isoformat()))
        return cur.rowcount > 0

    def frame(self, symbols: Sequence[str], field: str = "close", *, start: date | None = None,
              end: date | None = None, usable_only: bool = True) -> pd.DataFrame:
        """Tableau date × symbole d'un champ. Les valeurs absentes restent NaN (jamais comblées)."""
        if field not in _FIELDS:
            raise ValueError(f"Champ inconnu : {field}")
        if not symbols:
            return pd.DataFrame()
        ph = ",".join("?" * len(symbols))
        sql = f"SELECT obs_date, symbol, {field} AS v FROM price_obs WHERE symbol IN ({ph})"
        params: list[Any] = list(symbols)
        if usable_only:
            sql += f" AND status IN ({','.join('?' * len(USABLE))})"
            params += USABLE
        sql, params = self._range(sql, params, start, end)
        df = pd.read_sql_query(sql, self.db.conn, params=params)
        if df.empty:
            return pd.DataFrame(columns=list(symbols), dtype=float)
        out = df.pivot(index="obs_date", columns="symbol", values="v")
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index), name="date")
        return out.reindex(columns=list(symbols)).astype(float).sort_index()

    def status_frame(self, symbols: Sequence[str], *, start: date | None = None,
                     end: date | None = None) -> pd.DataFrame:
        """Statut de validation de chaque observation (pour signaler les valeurs estimées)."""
        if not symbols:
            return pd.DataFrame()
        ph = ",".join("?" * len(symbols))
        sql, params = self._range(
            f"SELECT obs_date, symbol, status FROM price_obs WHERE symbol IN ({ph})",
            list(symbols), start, end)
        df = pd.read_sql_query(sql, self.db.conn, params=params)
        if df.empty:
            return pd.DataFrame(columns=list(symbols))
        out = df.pivot(index="obs_date", columns="symbol", values="status")
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index), name="date")
        return out.reindex(columns=list(symbols)).sort_index()

    def freshness(self, symbols: Sequence[str], as_of: date,
                  stale_after_days: int) -> list[FreshnessRow]:
        """État de fraîcheur des données par titre à la date ``as_of``."""
        out: list[FreshnessRow] = []
        for sym in symbols:
            r = self.db.conn.execute(
                "SELECT MAX(obs_date) AS last, COUNT(*) AS n, "
                "SUM(status = 'estime') AS est FROM price_obs "
                f"WHERE symbol = ? AND status IN ({','.join('?' * len(USABLE))}) "
                "AND obs_date <= ?", (sym, *USABLE, as_of.isoformat())).fetchone()
            last = s2d(r["last"])
            if last is None:
                out.append(FreshnessRow(sym, None, None, 0, 0, "manquante"))
                continue
            age = (as_of - last).days
            state = "ancienne" if age > stale_after_days else "à jour"
            out.append(FreshnessRow(sym, last, age, int(r["n"]), int(r["est"] or 0), state))
        return out

    def audit_trail(self, symbol: str, d: date) -> list[dict[str, object]]:
        rows = self.db.conn.execute(
            "SELECT * FROM price_obs_audit WHERE symbol=? AND obs_date=? ORDER BY audit_id",
            (symbol, d.isoformat()))
        return [dict(r) for r in rows]

    def count(self) -> int:
        return int(self.db.conn.execute("SELECT COUNT(*) FROM price_obs").fetchone()[0])

    @staticmethod
    def _range(sql: str, params: list[Any], start: date | None,
               end: date | None) -> tuple[str, list[Any]]:
        if start is not None:
            sql += " AND obs_date >= ?"
            params = [*params, start.isoformat()]
        if end is not None:
            sql += " AND obs_date <= ?"
            params = [*params, end.isoformat()]
        return sql, params
