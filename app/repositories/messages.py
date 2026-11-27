from app.core.database import Database, row_to_dict, utcnow_iso
from app.domain import MessageSource


class MessageRepository:
    def __init__(self, db: Database):
        self._db = db
        self._workspace_url = ""

    def set_workspace_url(self, url: str) -> None:
        self._workspace_url = url if url.endswith("/") else url + "/"

    def permalink(self, channel_id: str, ts: str, thread_ts: str | None = None) -> str | None:
        if not self._workspace_url:
            return None
        link = f"{self._workspace_url}archives/{channel_id}/p{ts.replace('.', '')}"
        if thread_ts and thread_ts != ts:
            link += f"?thread_ts={thread_ts}&cid={channel_id}"
        return link

    def store(
        self,
        *,
        workspace_id: str,
        channel_id: str,
        ts: str,
        thread_ts: str | None,
        user_id: str | None,
        text: str,
        source: MessageSource,
    ) -> int | None:
        """Returns the new message id, or None if this Slack message was already stored."""
        processed = utcnow_iso() if source != "channel" else None
        with self._db.tx() as conn:
            cur = conn.execute(
                """INSERT OR IGNORE INTO messages
                   (workspace_id, channel_id, ts, thread_ts, user_id, text, source, permalink, created_at, processed_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (
                    workspace_id,
                    channel_id,
                    ts,
                    thread_ts,
                    user_id,
                    text,
                    source,
                    self.permalink(channel_id, ts, thread_ts),
                    utcnow_iso(),
                    processed,
                ),
            )
            return cur.lastrowid if cur.rowcount else None

    def get(self, message_id: int) -> dict | None:
        with self._db.read() as conn:
            return row_to_dict(conn.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone())

    def recent_context(
        self, workspace_id: str, channel_id: str, before_ts: str, thread_ts: str | None, limit: int = 15
    ) -> list[dict]:
        with self._db.read() as conn:
            if thread_ts:
                rows = conn.execute(
                    """SELECT * FROM messages WHERE workspace_id=? AND channel_id=?
                       AND (thread_ts=? OR ts=?) AND ts < ? ORDER BY ts DESC LIMIT ?""",
                    (workspace_id, channel_id, thread_ts, thread_ts, before_ts, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """SELECT * FROM messages WHERE workspace_id=? AND channel_id=?
                       AND (thread_ts IS NULL OR thread_ts=ts) AND ts < ? ORDER BY ts DESC LIMIT ?""",
                    (workspace_id, channel_id, before_ts, limit),
                ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def pending(self, limit: int = 50, max_attempts: int = 3) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                """SELECT * FROM messages WHERE source='channel' AND processed_at IS NULL AND attempts < ?
                   ORDER BY ts LIMIT ?""",
                (max_attempts, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_processed(self, message_id: int, error: str | None = None) -> None:
        with self._db.tx() as conn:
            if error:
                conn.execute("UPDATE messages SET attempts=attempts+1, error=? WHERE id=?", (error[:1000], message_id))
            else:
                conn.execute(
                    "UPDATE messages SET processed_at=?, error=NULL, attempts=attempts+1 WHERE id=?",
                    (utcnow_iso(), message_id),
                )
