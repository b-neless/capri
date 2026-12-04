"""Versioned schema migrations.

Rules (see docs/DATA.md):
* Never edit a migration that has shipped. Add a new one.
* Each migration is a list of single statements executed inside one transaction.
* Migrations must be forward-only and must preserve user data.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]


_V1 = (
    # --- counters (event-sourced) -----------------------------------------------------
    """CREATE TABLE counters (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        name_key TEXT NOT NULL UNIQUE,
        description TEXT NOT NULL DEFAULT '',
        unit TEXT NOT NULL DEFAULT '',
        step REAL NOT NULL DEFAULT 1,
        goal REAL,
        profile TEXT,
        paused INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE counter_sessions (
        id INTEGER PRIMARY KEY,
        counter_id INTEGER NOT NULL REFERENCES counters(id) ON DELETE CASCADE,
        label TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL,
        ended_at TEXT
    )""",
    "CREATE INDEX idx_counter_sessions_open ON counter_sessions(counter_id, ended_at)",
    """CREATE TABLE counter_events (
        id INTEGER PRIMARY KEY,
        counter_id INTEGER NOT NULL REFERENCES counters(id) ON DELETE CASCADE,
        session_id INTEGER REFERENCES counter_sessions(id) ON DELETE SET NULL,
        kind TEXT NOT NULL CHECK (kind IN ('adjust', 'set', 'reset')),
        delta REAL NOT NULL,
        source TEXT NOT NULL,
        note TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        undone_at TEXT
    )""",
    "CREATE INDEX idx_counter_events_counter ON counter_events(counter_id, created_at)",
    # --- memory with full-text search -------------------------------------------------
    """CREATE TABLE memories (
        id INTEGER PRIMARY KEY,
        uid TEXT NOT NULL UNIQUE,
        content TEXT NOT NULL,
        category TEXT NOT NULL CHECK (category IN
            ('semantic', 'episodic', 'procedural', 'preference', 'project')),
        subject TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL,
        app_context TEXT NOT NULL DEFAULT '',
        project TEXT NOT NULL DEFAULT '',
        confidence REAL NOT NULL DEFAULT 1.0,
        importance REAL NOT NULL DEFAULT 0.5,
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal', 'personal', 'sensitive')),
        confirmed INTEGER NOT NULL DEFAULT 1,
        expires_at TEXT,
        superseded_by INTEGER REFERENCES memories(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        last_accessed_at TEXT
    )""",
    """CREATE VIRTUAL TABLE memories_fts USING fts5(
        content, subject, content='memories', content_rowid='id', tokenize='porter unicode61'
    )""",
    """CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
        INSERT INTO memories_fts(rowid, content, subject) VALUES (new.id, new.content, new.subject);
    END""",
    """CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
        INSERT INTO memories_fts(memories_fts, rowid, content, subject)
        VALUES ('delete', old.id, old.content, old.subject);
    END""",
    """CREATE TRIGGER memories_au AFTER UPDATE OF content, subject ON memories BEGIN
        INSERT INTO memories_fts(memories_fts, rowid, content, subject)
        VALUES ('delete', old.id, old.content, old.subject);
        INSERT INTO memories_fts(rowid, content, subject) VALUES (new.id, new.content, new.subject);
    END""",
    # --- conversations ----------------------------------------------------------------
    """CREATE TABLE conversations (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL DEFAULT '',
        private INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE TABLE messages (
        id INTEGER PRIMARY KEY,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
        content TEXT NOT NULL,
        meta TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL
    )""",
    "CREATE INDEX idx_messages_conversation ON messages(conversation_id, id)",
    # --- audit log --------------------------------------------------------------------
    """CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY,
        created_at TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        args TEXT NOT NULL DEFAULT '{}',
        decision TEXT NOT NULL,
        outcome TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        task_id TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX idx_audit_created ON audit_log(created_at)",
    # --- overlay layouts --------------------------------------------------------------
    """CREATE TABLE overlay_layouts (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE,
        profile TEXT,
        spec TEXT NOT NULL,
        active INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL
    )""",
    # --- timers -----------------------------------------------------------------------
    """CREATE TABLE timers (
        id INTEGER PRIMARY KEY,
        label TEXT NOT NULL DEFAULT '',
        duration_s REAL NOT NULL,
        created_at TEXT NOT NULL,
        due_at TEXT NOT NULL,
        fired_at TEXT,
        cancelled_at TEXT
    )""",
    "CREATE INDEX idx_timers_due ON timers(due_at)",
)

MIGRATIONS: tuple[Migration, ...] = (Migration(1, "initial schema", _V1),)
