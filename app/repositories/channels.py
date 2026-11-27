from app.core.database import Database, utcnow_iso


class ChannelRepository:
    def __init__(self, db: Database):
        self._db = db

    def enable(self, workspace_id: str, channel_id: str, name: str | None, user_id: str) -> None:
        with self._db.tx() as conn:
            conn.execute(
                """INSERT INTO channels (workspace_id, channel_id, name, enabled, enabled_by, enabled_at)
                   VALUES (?,?,?,1,?,?)
                   ON CONFLICT(workspace_id, channel_id) DO UPDATE SET
                     enabled=1, name=excluded.name, enabled_by=excluded.enabled_by, enabled_at=excluded.enabled_at""",
                (workspace_id, channel_id, name, user_id, utcnow_iso()),
            )
            self._db.audit(
                conn,
                workspace_id=workspace_id,
                actor=user_id,
                action="channel_enabled",
                target_type="channel",
                after={"channel_id": channel_id, "name": name},
            )

    def disable(self, workspace_id: str, channel_id: str, user_id: str) -> None:
        with self._db.tx() as conn:
            conn.execute(
                "UPDATE channels SET enabled=0 WHERE workspace_id=? AND channel_id=?", (workspace_id, channel_id)
            )
            self._db.audit(
                conn,
                workspace_id=workspace_id,
                actor=user_id,
                action="channel_disabled",
                target_type="channel",
                after={"channel_id": channel_id},
            )

    def is_enabled(self, workspace_id: str, channel_id: str) -> bool:
        with self._db.read() as conn:
            r = conn.execute(
                "SELECT enabled FROM channels WHERE workspace_id=? AND channel_id=?", (workspace_id, channel_id)
            ).fetchone()
        return bool(r and r["enabled"])

    def display_name(self, workspace_id: str, channel_id: str | None) -> str:
        if not channel_id:
            return "?"
        with self._db.read() as conn:
            r = conn.execute(
                "SELECT name FROM channels WHERE workspace_id=? AND channel_id=?", (workspace_id, channel_id)
            ).fetchone()
        return f"#{r['name']}" if r and r["name"] else channel_id
