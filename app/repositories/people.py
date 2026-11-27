from app.core.database import Database, utcnow_iso


class PeopleRepository:
    def __init__(self, db: Database):
        self._db = db

    def upsert(self, workspace_id: str, members: list[dict]) -> int:
        n = 0
        with self._db.tx() as conn:
            for m in members:
                if m.get("deleted"):
                    continue
                profile = m.get("profile") or {}
                conn.execute(
                    """INSERT INTO users (workspace_id, user_id, name, real_name, email, tz, is_bot, updated_at)
                       VALUES (?,?,?,?,?,?,?,?)
                       ON CONFLICT(workspace_id, user_id) DO UPDATE SET
                         name=excluded.name, real_name=excluded.real_name, email=excluded.email,
                         tz=excluded.tz, is_bot=excluded.is_bot, updated_at=excluded.updated_at""",
                    (
                        workspace_id,
                        m["id"],
                        profile.get("display_name") or m.get("name"),
                        profile.get("real_name") or m.get("real_name"),
                        profile.get("email"),
                        m.get("tz"),
                        1 if (m.get("is_bot") or m["id"] == "USLACKBOT") else 0,
                        utcnow_iso(),
                    ),
                )
                n += 1
        return n

    def roster(self, workspace_id: str) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                "SELECT user_id, name, real_name FROM users WHERE workspace_id=? AND is_bot=0 ORDER BY real_name",
                (workspace_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def known(self, workspace_id: str, user_id: str | None) -> bool:
        if not user_id:
            return False
        with self._db.read() as conn:
            row = conn.execute(
                "SELECT 1 FROM users WHERE workspace_id=? AND user_id=?", (workspace_id, user_id)
            ).fetchone()
        return row is not None

    def name_of(self, workspace_id: str, user_id: str | None) -> str:
        if not user_id:
            return "unknown"
        with self._db.read() as conn:
            r = conn.execute(
                "SELECT name, real_name FROM users WHERE workspace_id=? AND user_id=?", (workspace_id, user_id)
            ).fetchone()
        if not r:
            return user_id
        return r["real_name"] or r["name"] or user_id

    def roster_text(self, workspace_id: str) -> str:
        lines = [
            f"- {u['user_id']}: {u['real_name'] or u['name']}"
            + (f" (@{u['name']})" if u["name"] and u["name"] != u["real_name"] else "")
            for u in self.roster(workspace_id)
        ]
        return "\n".join(lines) or "- (no users synced)"

    def resolve(
        self, workspace_id: str, ref: str | None, current_user_id: str | None = None
    ) -> tuple[str | None, list[str]]:
        """Returns (user_id, candidates); user_id is None when nothing or more than one person matches."""
        if not ref:
            return None, []
        ref = ref.strip().strip("<>@").lower()
        if ref in ("me", "myself", "i") and current_user_id:
            return current_user_id, [current_user_id]
        people = self.roster(workspace_id)
        for u in people:
            if u["user_id"].lower() == ref:
                return u["user_id"], [u["user_id"]]
        exact, partial = [], []
        for u in people:
            names = [n.lower() for n in (u["name"], u["real_name"]) if n]
            first_names = [n.split()[0] for n in names if n.split()]
            if ref in names or ref in first_names:
                exact.append(u["user_id"])
            elif any(ref in n for n in names):
                partial.append(u["user_id"])
        matches = exact or partial
        return (matches[0] if len(matches) == 1 else None), matches
