-- ACPO — schéma v2 : instantanés de séance publiés par la source (variation du jour,
-- cours veille, valeur des transactions, capitalisation, variation des indices).
CREATE TABLE market_snapshot (
    session_date   TEXT NOT NULL CHECK (date(session_date) IS session_date),
    kind           TEXT NOT NULL CHECK (kind IN ('action', 'indice', 'marche')),
    code           TEXT NOT NULL,
    label          TEXT NOT NULL DEFAULT '',
    value          REAL,
    previous_value REAL,
    change_pct     REAL,               -- variation publiée, en %
    volume         REAL,
    source_id      TEXT NOT NULL REFERENCES data_source(source_id),
    PRIMARY KEY (session_date, kind, code)
) WITHOUT ROWID;
