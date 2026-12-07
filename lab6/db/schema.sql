-- SQLite schema for quotes warehouse (variant 3)
-- Business key as primary key, SCD2-style history, rejects table

PRAGMA foreign_keys = ON;

-- Основная таблица цитат (текущее состояние)
CREATE TABLE IF NOT EXISTS quotes (
    business_key        TEXT PRIMARY KEY,
    quote               TEXT NOT NULL,
    author              TEXT NOT NULL,
    tags_json           TEXT NOT NULL DEFAULT '[]',  -- JSON array
    author_birth_date   TEXT,
    author_birth_location TEXT,
    author_bio          TEXT,
    author_url          TEXT,
    source              TEXT NOT NULL,
    source_url          TEXT,
    parser_version      TEXT,
    collected_at        TEXT NOT NULL,               -- ISO 8601 UTC
    updated_at          TEXT NOT NULL,               -- ISO 8601 UTC
    api_id              INTEGER,
    CHECK (length(quote) >= 10),
    CHECK (length(author) >= 2),
    CHECK (length(business_key) >= 10)
);

CREATE INDEX IF NOT EXISTS idx_quotes_author ON quotes(author);
CREATE INDEX IF NOT EXISTS idx_quotes_source ON quotes(source);
CREATE INDEX IF NOT EXISTS idx_quotes_collected ON quotes(collected_at);

-- Нормализованные теги (связь многие-ко-многим)
CREATE TABLE IF NOT EXISTS tags (
    tag_id              INTEGER PRIMARY KEY AUTOINCREMENT,
    tag                 TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS quote_tags (
    business_key        TEXT NOT NULL REFERENCES quotes(business_key) ON DELETE CASCADE,
    tag_id              INTEGER NOT NULL REFERENCES tags(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (business_key, tag_id)
);

-- Отбракованные записи
CREATE TABLE IF NOT EXISTS rejects (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    payload_json        TEXT NOT NULL,
    reason              TEXT NOT NULL,
    step                TEXT,
    rejected_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- История изменений (SCD Type 2)
CREATE TABLE IF NOT EXISTS quotes_history (
    hist_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    business_key        TEXT NOT NULL,
    quote               TEXT NOT NULL,
    author              TEXT NOT NULL,
    tags_json           TEXT,
    source              TEXT,
    collected_at        TEXT,
    valid_from          TEXT NOT NULL,   -- ISO 8601
    valid_to            TEXT,            -- NULL = current
    is_current          INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0,1))
);

CREATE INDEX IF NOT EXISTS idx_hist_key ON quotes_history(business_key);
CREATE INDEX IF NOT EXISTS idx_hist_current ON quotes_history(business_key, is_current);
