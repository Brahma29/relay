import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS channels (
    workspace_id TEXT NOT NULL,
    channel_id   TEXT NOT NULL,
    name         TEXT,
    enabled      INTEGER NOT NULL DEFAULT 1,
    enabled_by   TEXT,
    enabled_at   TEXT,
    PRIMARY KEY (workspace_id, channel_id)
);

CREATE TABLE IF NOT EXISTS users (
    workspace_id TEXT NOT NULL,
    user_id      TEXT NOT NULL,
    name         TEXT,
    real_name    TEXT,
    email        TEXT,
    tz           TEXT,
    is_bot       INTEGER NOT NULL DEFAULT 0,
    updated_at   TEXT,
    PRIMARY KEY (workspace_id, user_id)
);

CREATE TABLE IF NOT EXISTS messages (
    id            INTEGER PRIMARY KEY,
    workspace_id  TEXT NOT NULL,
    channel_id    TEXT NOT NULL,
    ts            TEXT NOT NULL,
    thread_ts     TEXT,
    user_id       TEXT,
    text          TEXT,
    source        TEXT NOT NULL DEFAULT 'channel',
    permalink     TEXT,
    created_at    TEXT NOT NULL,
    processed_at  TEXT,
    attempts      INTEGER NOT NULL DEFAULT 0,
    error         TEXT,
    UNIQUE (workspace_id, channel_id, ts)
);
CREATE INDEX IF NOT EXISTS idx_messages_pending ON messages (processed_at, source);
CREATE INDEX IF NOT EXISTS idx_messages_channel ON messages (workspace_id, channel_id, ts);

CREATE TABLE IF NOT EXISTS memories (
    id                INTEGER PRIMARY KEY,
    workspace_id      TEXT NOT NULL,
    kind              TEXT NOT NULL,
    content           TEXT NOT NULL,
    status            TEXT NOT NULL,
    owner_id          TEXT,
    creator_id        TEXT,
    project           TEXT,
    due_at            TEXT,
    rationale         TEXT,
    confidence        REAL,
    supersedes_id     INTEGER REFERENCES memories(id),
    superseded_by     INTEGER REFERENCES memories(id),
    source_message_id INTEGER REFERENCES messages(id),
    channel_id        TEXT,
    embedding         BLOB,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_memories_ws_kind ON memories (workspace_id, kind, status);
CREATE INDEX IF NOT EXISTS idx_memories_owner ON memories (workspace_id, owner_id);

CREATE TABLE IF NOT EXISTS reminders (
    id              INTEGER PRIMARY KEY,
    workspace_id    TEXT NOT NULL,
    memory_id       INTEGER NOT NULL REFERENCES memories(id),
    recipient_id    TEXT NOT NULL,
    kind            TEXT NOT NULL,
    scheduled_at    TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    note            TEXT,
    attempts        INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT,
    sent_at         TEXT,
    slack_channel   TEXT,
    slack_ts        TEXT,
    error           TEXT,
    created_by      TEXT,
    created_at      TEXT NOT NULL,
    UNIQUE (memory_id, kind, recipient_id, scheduled_at)
);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders (status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_reminders_memory ON reminders (memory_id);

CREATE TABLE IF NOT EXISTS audit_log (
    id                INTEGER PRIMARY KEY,
    at                TEXT NOT NULL,
    workspace_id      TEXT,
    actor             TEXT,
    action            TEXT NOT NULL,
    target_type       TEXT,
    target_id         INTEGER,
    source_message_id INTEGER,
    before            TEXT,
    after             TEXT
);
CREATE INDEX IF NOT EXISTS idx_audit_target ON audit_log (target_type, target_id);
"""


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    d.pop("embedding", None)
    return d


class Database:
    def __init__(self, path: str):
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def audit(
        conn: sqlite3.Connection,
        *,
        workspace_id: str | None,
        actor: str | None,
        action: str,
        target_type: str | None = None,
        target_id: int | None = None,
        source_message_id: int | None = None,
        before: dict | None = None,
        after: dict | None = None,
    ) -> None:
        conn.execute(
            """INSERT INTO audit_log (at, workspace_id, actor, action, target_type, target_id,
                                      source_message_id, before, after)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                utcnow_iso(),
                workspace_id,
                actor,
                action,
                target_type,
                target_id,
                source_message_id,
                json.dumps(before, default=str) if before is not None else None,
                json.dumps(after, default=str) if after is not None else None,
            ),
        )

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self.read() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
