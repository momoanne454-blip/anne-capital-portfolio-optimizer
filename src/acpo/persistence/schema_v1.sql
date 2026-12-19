-- ACPO — schéma de base, version 1.
-- Dates au format ISO 8601 (AAAA-MM-JJ). Montants en FCFA.
-- Chaque observation de marché porte une source et un statut de validation.

CREATE TABLE app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE country (
    code  TEXT PRIMARY KEY CHECK (length(code) = 2),
    label TEXT NOT NULL
);

CREATE TABLE sector (
    code           TEXT PRIMARY KEY,
    label          TEXT NOT NULL,
    classification TEXT NOT NULL            -- ex. « BRVM 2023 »
);

CREATE TABLE data_source (
    source_id  TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('fichier', 'saisie', 'connecteur', 'demo', 'referentiel')),
    url        TEXT,
    notes      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

CREATE TABLE security (
    symbol         TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    isin           TEXT UNIQUE,
    country_code   TEXT NOT NULL REFERENCES country(code),
    sector_code    TEXT REFERENCES sector(code),
    listing_date   TEXT CHECK (listing_date IS NULL OR date(listing_date) IS listing_date),
    delisting_date TEXT CHECK (delisting_date IS NULL OR date(delisting_date) IS delisting_date),
    status         TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    source_id      TEXT NOT NULL REFERENCES data_source(source_id),
    notes          TEXT NOT NULL DEFAULT '',
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    CHECK (delisting_date IS NULL OR listing_date IS NULL OR delisting_date >= listing_date)
);

CREATE TABLE import_batch (
    batch_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id   TEXT NOT NULL REFERENCES data_source(source_id),
    file_name   TEXT,
    file_sha256 TEXT,
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    rows_read     INTEGER NOT NULL DEFAULT 0,
    rows_accepted INTEGER NOT NULL DEFAULT 0,
    rows_rejected INTEGER NOT NULL DEFAULT 0,
    report      TEXT NOT NULL DEFAULT ''       -- rapport de validation (JSON)
);

CREATE TABLE price_obs (
    symbol       TEXT NOT NULL REFERENCES security(symbol) ON DELETE CASCADE,
    obs_date     TEXT NOT NULL CHECK (date(obs_date) IS obs_date),
    open         REAL CHECK (open IS NULL OR open > 0),
    high         REAL CHECK (high IS NULL OR high > 0),
    low          REAL CHECK (low IS NULL OR low > 0),
    close        REAL NOT NULL CHECK (close > 0),
    volume       REAL CHECK (volume IS NULL OR volume >= 0),
    value_traded REAL CHECK (value_traded IS NULL OR value_traded >= 0),
    source_id    TEXT NOT NULL REFERENCES data_source(source_id),
    status       TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    batch_id     INTEGER REFERENCES import_batch(batch_id),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    PRIMARY KEY (symbol, obs_date),
    CHECK (high IS NULL OR low IS NULL OR high >= low)
) WITHOUT ROWID;
CREATE INDEX ix_price_obs_date ON price_obs(obs_date);

-- Historisation : toute modification ou suppression d'un cours est conservée.
CREATE TABLE price_obs_audit (
    audit_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    action       TEXT NOT NULL CHECK (action IN ('UPDATE', 'DELETE')),
    changed_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    symbol TEXT NOT NULL, obs_date TEXT NOT NULL,
    open REAL, high REAL, low REAL, close REAL, volume REAL, value_traded REAL,
    source_id TEXT, status TEXT, batch_id INTEGER
);
CREATE TRIGGER trg_price_obs_update AFTER UPDATE ON price_obs
BEGIN
    INSERT INTO price_obs_audit (action, symbol, obs_date, open, high, low, close, volume,
                                 value_traded, source_id, status, batch_id)
    VALUES ('UPDATE', OLD.symbol, OLD.obs_date, OLD.open, OLD.high, OLD.low, OLD.close,
            OLD.volume, OLD.value_traded, OLD.source_id, OLD.status, OLD.batch_id);
END;
CREATE TRIGGER trg_price_obs_delete AFTER DELETE ON price_obs
BEGIN
    INSERT INTO price_obs_audit (action, symbol, obs_date, open, high, low, close, volume,
                                 value_traded, source_id, status, batch_id)
    VALUES ('DELETE', OLD.symbol, OLD.obs_date, OLD.open, OLD.high, OLD.low, OLD.close,
            OLD.volume, OLD.value_traded, OLD.source_id, OLD.status, OLD.batch_id);
END;

CREATE TABLE dividend (
    symbol       TEXT NOT NULL REFERENCES security(symbol) ON DELETE CASCADE,
    ex_date      TEXT NOT NULL CHECK (date(ex_date) IS ex_date),
    gross_amount REAL NOT NULL CHECK (gross_amount > 0),
    net_amount   REAL CHECK (net_amount IS NULL OR (net_amount > 0 AND net_amount <= gross_amount)),
    payment_date TEXT CHECK (payment_date IS NULL OR payment_date >= ex_date),
    fiscal_year  INTEGER,
    source_id    TEXT NOT NULL REFERENCES data_source(source_id),
    status       TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    batch_id     INTEGER REFERENCES import_batch(batch_id),
    PRIMARY KEY (symbol, ex_date)
) WITHOUT ROWID;

CREATE TABLE corporate_action (
    symbol         TEXT NOT NULL REFERENCES security(symbol) ON DELETE CASCADE,
    effective_date TEXT NOT NULL CHECK (date(effective_date) IS effective_date),
    action_type    TEXT NOT NULL,
    ratio          REAL CHECK (ratio IS NULL OR ratio > 0),
    notes          TEXT NOT NULL DEFAULT '',
    source_id      TEXT NOT NULL REFERENCES data_source(source_id),
    status         TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    PRIMARY KEY (symbol, effective_date, action_type)
) WITHOUT ROWID;

CREATE TABLE market_cap_obs (
    symbol             TEXT NOT NULL REFERENCES security(symbol) ON DELETE CASCADE,
    obs_date           TEXT NOT NULL CHECK (date(obs_date) IS obs_date),
    shares_outstanding REAL CHECK (shares_outstanding IS NULL OR shares_outstanding > 0),
    market_cap         REAL CHECK (market_cap IS NULL OR market_cap > 0),
    source_id          TEXT NOT NULL REFERENCES data_source(source_id),
    status             TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    PRIMARY KEY (symbol, obs_date)
) WITHOUT ROWID;

CREATE TABLE market_index (
    code  TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE index_obs (
    index_code TEXT NOT NULL REFERENCES market_index(code) ON DELETE CASCADE,
    obs_date   TEXT NOT NULL CHECK (date(obs_date) IS obs_date),
    value      REAL NOT NULL CHECK (value > 0),
    source_id  TEXT NOT NULL REFERENCES data_source(source_id),
    status     TEXT NOT NULL CHECK (status IN ('brut', 'valide', 'corrige', 'estime', 'rejete')),
    batch_id   INTEGER REFERENCES import_batch(batch_id),
    PRIMARY KEY (index_code, obs_date)
) WITHOUT ROWID;

CREATE TABLE portfolio (
    portfolio_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,
    description  TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);

CREATE TABLE portfolio_transaction (
    transaction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id   INTEGER NOT NULL REFERENCES portfolio(portfolio_id) ON DELETE CASCADE,
    trade_date     TEXT NOT NULL CHECK (date(trade_date) IS trade_date),
    tx_type        TEXT NOT NULL CHECK (tx_type IN ('achat', 'vente', 'dividende', 'apport', 'retrait', 'frais')),
    symbol         TEXT REFERENCES security(symbol),
    quantity       REAL CHECK (quantity IS NULL OR quantity > 0),
    price          REAL CHECK (price IS NULL OR price > 0),
    amount         REAL NOT NULL,
    fees           REAL NOT NULL DEFAULT 0 CHECK (fees >= 0),
    notes          TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now'))
);
CREATE INDEX ix_tx_portfolio ON portfolio_transaction(portfolio_id, trade_date);

-- Exécutions d'optimisation / de backtest : paramètres et résultats pour la reproductibilité.
CREATE TABLE analysis_run (
    run_id           INTEGER PRIMARY KEY AUTOINCREMENT,
    kind             TEXT NOT NULL CHECK (kind IN ('optimisation', 'backtest', 'risque', 'simulation')),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S', 'now')),
    method           TEXT NOT NULL,
    status           TEXT NOT NULL,
    parameters       TEXT NOT NULL,     -- JSON
    result           TEXT NOT NULL,     -- JSON
    data_fingerprint TEXT NOT NULL,     -- empreinte SHA-256 des données d'entrée
    software_version TEXT NOT NULL
);
