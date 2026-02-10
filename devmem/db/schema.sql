-- DevMem Database Schema
-- SQLite with sqlite-vec extension for vector search

-- Raw terminal session logs
CREATE TABLE IF NOT EXISTS raw_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL DEFAULT (datetime('now')),
    command TEXT NOT NULL,
    cwd TEXT NOT NULL,
    full_text BLOB,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Extracted insights from sessions
CREATE TABLE IF NOT EXISTS insights (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER,
    type TEXT NOT NULL CHECK (type IN ('PREFERENCE', 'DECISION', 'FIX', 'ERROR_FIX')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES raw_sessions(id) ON DELETE SET NULL
);

-- Indexes for common queries
CREATE INDEX IF NOT EXISTS idx_raw_sessions_status ON raw_sessions(status);
CREATE INDEX IF NOT EXISTS idx_raw_sessions_timestamp ON raw_sessions(timestamp);
CREATE INDEX IF NOT EXISTS idx_insights_type ON insights(type);
CREATE INDEX IF NOT EXISTS idx_insights_session_id ON insights(session_id);

-- Trigger to update updated_at on raw_sessions
CREATE TRIGGER IF NOT EXISTS update_raw_sessions_timestamp 
    AFTER UPDATE ON raw_sessions
    FOR EACH ROW
BEGIN
    UPDATE raw_sessions SET updated_at = datetime('now') WHERE id = OLD.id;
END;
