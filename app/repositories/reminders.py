from app.core.database import Database, row_to_dict, utcnow_iso

MAX_SEND_ATTEMPTS = 3


class ReminderRepository:
    def __init__(self, db: Database):
        self._db = db

    def upsert_pending(
        self,
        *,
        workspace_id: str,
        memory_id: int,
        recipient_id: str,
        kind: str,
        scheduled_at: str,
        note: str | None = None,
        created_by: str | None = None,
    ) -> None:
        """Creates the reminder, or revives it if it was cancelled or skipped. Sent reminders are never re-sent."""
        with self._db.tx() as conn:
            conn.execute(
                """INSERT INTO reminders (workspace_id, memory_id, recipient_id, kind, scheduled_at, note,
                                          created_by, created_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(memory_id, kind, recipient_id, scheduled_at) DO UPDATE SET
                     status='pending', error=NULL, attempts=0, note=excluded.note
                   WHERE reminders.status IN ('cancelled', 'skipped')""",
                (workspace_id, memory_id, recipient_id, kind, scheduled_at, note, created_by, utcnow_iso()),
            )

    def get(self, reminder_id: int) -> dict | None:
        with self._db.read() as conn:
            return row_to_dict(conn.execute("SELECT * FROM reminders WHERE id=?", (reminder_id,)).fetchone())

    def pending_for(self, memory_id: int) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE memory_id=? AND status='pending' ORDER BY scheduled_at", (memory_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def for_memory(self, memory_id: int) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE memory_id=? ORDER BY scheduled_at, id", (memory_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def due(self, now_utc: str, limit: int = 50) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE status='pending' AND scheduled_at <= ? ORDER BY scheduled_at LIMIT ?",
                (now_utc, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def upcoming(self, workspace_id: str, recipient_id: str | None = None, limit: int = 20) -> list[dict]:
        sql = "SELECT * FROM reminders WHERE workspace_id=? AND status='pending'"
        params: list = [workspace_id]
        if recipient_id:
            sql += " AND recipient_id=?"
            params.append(recipient_id)
        with self._db.read() as conn:
            rows = conn.execute(sql + " ORDER BY scheduled_at LIMIT ?", (*params, limit)).fetchall()
        return [dict(r) for r in rows]

    def recently_sent(self, workspace_id: str, recipient_id: str | None, since_utc: str, limit: int = 10) -> list[dict]:
        sql = "SELECT * FROM reminders WHERE workspace_id=? AND status='sent' AND sent_at >= ?"
        params: list = [workspace_id, since_utc]
        if recipient_id:
            sql += " AND recipient_id=?"
            params.append(recipient_id)
        with self._db.read() as conn:
            rows = conn.execute(sql + " ORDER BY sent_at DESC LIMIT ?", (*params, limit)).fetchall()
        return [dict(r) for r in rows]

    def claim(self, reminder_id: int) -> bool:
        with self._db.tx() as conn:
            cur = conn.execute(
                """UPDATE reminders SET status='sending', attempts=attempts+1, last_attempt_at=?
                   WHERE id=? AND status='pending'""",
                (utcnow_iso(), reminder_id),
            )
            return cur.rowcount == 1

    def cancel(self, reminder_ids: list[int], reason: str, *, actor: str) -> int:
        if not reminder_ids:
            return 0
        with self._db.tx() as conn:
            for reminder_id in reminder_ids:
                cur = conn.execute(
                    "UPDATE reminders SET status='cancelled', error=? WHERE id=? AND status='pending'",
                    (reason, reminder_id),
                )
                if cur.rowcount:
                    self._audit(conn, reminder_id, actor, "reminder_cancelled", {"reason": reason})
        return len(reminder_ids)

    def mark_sent(self, reminder_id: int, channel: str, ts: str) -> None:
        with self._db.tx() as conn:
            conn.execute(
                "UPDATE reminders SET status='sent', sent_at=?, slack_channel=?, slack_ts=?, error=NULL WHERE id=?",
                (utcnow_iso(), channel, ts, reminder_id),
            )
            self._audit(conn, reminder_id, "scheduler", "reminder_sent", {"channel": channel, "ts": ts})

    def mark_skipped(self, reminder_id: int, reason: str) -> None:
        with self._db.tx() as conn:
            conn.execute("UPDATE reminders SET status='skipped', error=? WHERE id=?", (reason, reminder_id))
            self._audit(conn, reminder_id, "scheduler", "reminder_skipped", {"reason": reason})

    def mark_failed(self, reminder_id: int, error: str) -> None:
        """Returns the reminder to the queue until it has used MAX_SEND_ATTEMPTS, then gives up."""
        with self._db.tx() as conn:
            conn.execute(
                """UPDATE reminders SET error=?,
                     status=CASE WHEN attempts >= ? THEN 'failed' ELSE 'pending' END
                   WHERE id=?""",
                (error[:500], MAX_SEND_ATTEMPTS, reminder_id),
            )
            self._audit(conn, reminder_id, "scheduler", "reminder_failed", {"error": error[:500]})

    def _audit(self, conn, reminder_id: int, actor: str, action: str, after: dict) -> None:
        row = conn.execute("SELECT workspace_id, memory_id FROM reminders WHERE id=?", (reminder_id,)).fetchone()
        self._db.audit(
            conn,
            workspace_id=row["workspace_id"] if row else None,
            actor=actor,
            action=action,
            target_type="reminder",
            target_id=reminder_id,
            after={**after, "memory_id": row["memory_id"] if row else None},
        )
