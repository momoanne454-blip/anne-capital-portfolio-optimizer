-- ACPO — schéma v3 : suivi des portefeuilles.
-- La table portfolio (v1) reçoit l'allocation cible ; le journal réservé en v1
-- (portfolio_transaction, jamais alimenté par l'application) est remplacé par
-- portfolio_txn, dont les contraintes suivent les règles du journal. Les éventuelles
-- lignes existantes sont reprises.
ALTER TABLE portfolio ADD COLUMN target_json TEXT;
ALTER TABLE portfolio ADD COLUMN target_label TEXT NOT NULL DEFAULT '';

CREATE TABLE portfolio_txn (
    txn_id       INTEGER PRIMARY KEY,
    portfolio_id INTEGER NOT NULL REFERENCES portfolio(portfolio_id) ON DELETE CASCADE,
    txn_date     TEXT NOT NULL CHECK (date(txn_date) IS txn_date),
    kind         TEXT NOT NULL CHECK (kind IN ('depot', 'retrait', 'achat', 'vente',
                                               'dividende', 'frais')),
    symbol       TEXT,
    quantity     REAL,
    price        REAL,
    fees         REAL NOT NULL DEFAULT 0 CHECK (fees >= 0),
    amount       REAL,                 -- FCFA : dépôt, retrait, dividende, frais
    note         TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (kind NOT IN ('achat', 'vente') OR (symbol IS NOT NULL AND quantity > 0
                                              AND price > 0)),
    CHECK (kind NOT IN ('depot', 'retrait', 'frais') OR amount > 0),
    CHECK (kind <> 'dividende' OR (symbol IS NOT NULL AND amount > 0))
);
CREATE INDEX idx_txn_portfolio ON portfolio_txn(portfolio_id, txn_date, txn_id);

INSERT INTO portfolio_txn(portfolio_id, txn_date, kind, symbol, quantity, price, fees,
                          amount, note, created_at)
SELECT portfolio_id, trade_date,
       CASE tx_type WHEN 'apport' THEN 'depot' ELSE tx_type END,
       symbol, quantity, price, fees,
       CASE WHEN tx_type IN ('achat', 'vente') THEN NULL ELSE abs(amount) END,
       notes, created_at
FROM portfolio_transaction
WHERE (tx_type IN ('achat', 'vente') AND symbol IS NOT NULL AND quantity > 0 AND price > 0)
   OR (tx_type IN ('apport', 'retrait', 'frais') AND abs(amount) > 0)
   OR (tx_type = 'dividende' AND symbol IS NOT NULL AND abs(amount) > 0);

DROP INDEX ix_tx_portfolio;
DROP TABLE portfolio_transaction;
