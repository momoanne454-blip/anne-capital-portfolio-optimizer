"""Portefeuilles suivis et journal des opérations (schéma v3)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date

from acpo.core.errors import PersistenceError
from acpo.persistence.db import Database
from acpo.portfolio.ledger import LedgerError, Transaction, TxnKind, check_new, replay


@dataclass(frozen=True, slots=True)
class PortfolioRecord:
    portfolio_id: int
    name: str
    description: str
    target: dict[str, float] | None
    target_label: str


def _txn(r: sqlite3.Row) -> Transaction:
    return Transaction(date.fromisoformat(r["txn_date"]), TxnKind(r["kind"]), r["symbol"],
                       r["quantity"], r["price"], float(r["fees"]), r["amount"], r["note"],
                       int(r["txn_id"]))


class PortfolioRepository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ portefeuilles

    def create(self, name: str, description: str = "") -> int:
        name = name.strip()
        if not name:
            raise PersistenceError("Le nom du portefeuille est obligatoire.")
        try:
            with self.db.transaction() as c:
                cur = c.execute("INSERT INTO portfolio(name, description) VALUES (?, ?)",
                                (name, description))
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Un portefeuille « {name} » existe déjà.") from exc
        return int(cur.lastrowid or 0)

    def rename(self, pid: int, name: str) -> None:
        try:
            with self.db.transaction() as c:
                c.execute("UPDATE portfolio SET name = ? WHERE portfolio_id = ?",
                          (name.strip(), pid))
        except sqlite3.IntegrityError as exc:
            raise PersistenceError(f"Nom invalide ou déjà utilisé : « {name} ».") from exc

    def delete(self, pid: int) -> None:
        with self.db.transaction() as c:
            c.execute("DELETE FROM portfolio WHERE portfolio_id = ?", (pid,))

    def all(self) -> list[PortfolioRecord]:
        rows = self.db.conn.execute("SELECT * FROM portfolio ORDER BY name").fetchall()
        return [PortfolioRecord(int(r["portfolio_id"]), r["name"], r["description"],
                                json.loads(r["target_json"]) if r["target_json"] else None,
                                r["target_label"]) for r in rows]

    def get(self, pid: int) -> PortfolioRecord:
        for p in self.all():
            if p.portfolio_id == pid:
                return p
        raise PersistenceError(f"Portefeuille {pid} introuvable.")

    def set_target(self, pid: int, weights: dict[str, float] | None, label: str = "") -> None:
        if weights is not None:
            tot = sum(weights.values())
            if tot <= 0 or any(w < 0 for w in weights.values()):
                raise PersistenceError("Cible invalide : pondérations positives requises.")
            weights = {k: v / tot for k, v in weights.items() if v > 0}
        with self.db.transaction() as c:
            c.execute("UPDATE portfolio SET target_json = ?, target_label = ? "
                      "WHERE portfolio_id = ?",
                      (json.dumps(weights) if weights else None, label, pid))

    # ------------------------------------------------------------------ opérations

    def transactions(self, pid: int) -> list[Transaction]:
        rows = self.db.conn.execute(
            "SELECT * FROM portfolio_txn WHERE portfolio_id = ? ORDER BY txn_date, txn_id",
            (pid,)).fetchall()
        return [_txn(r) for r in rows]

    def add(self, pid: int, t: Transaction) -> int:
        """Ajoute une opération après avoir vérifié la cohérence du journal complet."""
        try:
            check_new(self.transactions(pid), t)
        except LedgerError as exc:
            raise PersistenceError(f"Opération refusée : {exc}") from exc
        with self.db.transaction() as c:
            cur = c.execute(
                "INSERT INTO portfolio_txn(portfolio_id, txn_date, kind, symbol, quantity, "
                "price, fees, amount, note) VALUES (?,?,?,?,?,?,?,?,?)",
                (pid, t.txn_date.isoformat(), t.kind.value, t.symbol, t.quantity, t.price,
                 t.fees, t.amount, t.note))
        return int(cur.lastrowid or 0)

    def remove(self, pid: int, txn_id: int) -> None:
        rest = [t for t in self.transactions(pid) if t.txn_id != txn_id]
        try:
            replay(rest)
        except LedgerError as exc:
            raise PersistenceError("Suppression refusée : le journal deviendrait incohérent "
                                   f"({exc}).") from exc
        with self.db.transaction() as c:
            c.execute("DELETE FROM portfolio_txn WHERE portfolio_id = ? AND txn_id = ?",
                      (pid, txn_id))
