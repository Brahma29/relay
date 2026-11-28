from collections.abc import Callable

import numpy as np

from app.ai.embeddings import Embedder, from_blob, to_blob
from app.core.database import Database, row_to_dict, utcnow_iso

UPDATABLE_FIELDS = ("content", "status", "owner_id", "project", "due_at", "rationale", "confidence")


class MemoryRepository:
    def __init__(self, db: Database, embedder: Embedder):
        self._db = db
        self._embedder = embedder
        self._listeners: list[Callable[[int, str], None]] = []

    def subscribe(self, listener: Callable[[int, str], None]) -> None:
        self._listeners.append(listener)

    def _changed(self, memory_id: int, workspace_id: str) -> None:
        for listener in self._listeners:
            listener(memory_id, workspace_id)

    def get(self, memory_id: int, workspace_id: str, include_deleted: bool = False) -> dict | None:
        sql = "SELECT * FROM memories WHERE id=? AND workspace_id=?"
        if not include_deleted:
            sql += " AND deleted_at IS NULL"
        with self._db.read() as conn:
            return row_to_dict(conn.execute(sql, (memory_id, workspace_id)).fetchone())

    def create(
        self,
        *,
        workspace_id: str,
        kind: str,
        content: str,
        status: str,
        actor: str,
        owner_id: str | None = None,
        creator_id: str | None = None,
        project: str | None = None,
        due_at: str | None = None,
        rationale: str | None = None,
        confidence: float | None = None,
        supersedes_id: int | None = None,
        source_message_id: int | None = None,
        channel_id: str | None = None,
        vec: np.ndarray | None = None,
    ) -> int:
        if vec is None:
            vec = self._embedder.embed_passage(content)
        now = utcnow_iso()
        with self._db.tx() as conn:
            cur = conn.execute(
                """INSERT INTO memories (workspace_id, kind, content, status, owner_id, creator_id, project,
                     due_at, rationale, confidence, supersedes_id, source_message_id, channel_id, embedding,
                     created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    workspace_id,
                    kind,
                    content,
                    status,
                    owner_id,
                    creator_id,
                    project,
                    due_at,
                    rationale,
                    confidence,
                    supersedes_id,
                    source_message_id,
                    channel_id,
                    to_blob(vec),
                    now,
                    now,
                ),
            )
            memory_id = cur.lastrowid
            if supersedes_id:
                old = conn.execute("SELECT status FROM memories WHERE id=?", (supersedes_id,)).fetchone()
                conn.execute(
                    "UPDATE memories SET status='superseded', superseded_by=?, updated_at=? WHERE id=?",
                    (memory_id, now, supersedes_id),
                )
                self._db.audit(
                    conn,
                    workspace_id=workspace_id,
                    actor=actor,
                    action="superseded",
                    target_type="memory",
                    target_id=supersedes_id,
                    source_message_id=source_message_id,
                    before={"status": old["status"] if old else None},
                    after={"status": "superseded", "superseded_by": memory_id},
                )
            self._db.audit(
                conn,
                workspace_id=workspace_id,
                actor=actor,
                action="created",
                target_type="memory",
                target_id=memory_id,
                source_message_id=source_message_id,
                after={
                    "kind": kind,
                    "content": content,
                    "status": status,
                    "owner_id": owner_id,
                    "due_at": due_at,
                    "project": project,
                    "supersedes_id": supersedes_id,
                },
            )
        self._changed(memory_id, workspace_id)
        return memory_id

    def update(
        self, memory_id: int, workspace_id: str, changes: dict, *, actor: str, source_message_id: int | None = None
    ) -> dict | None:
        """Returns {"before", "after"} for the fields that changed, or None if nothing changed."""
        current = self.get(memory_id, workspace_id)
        if not current:
            return None
        changes = {k: v for k, v in changes.items() if k in UPDATABLE_FIELDS and current.get(k) != v}
        if not changes:
            return None
        before = {k: current.get(k) for k in changes}
        assignments = ", ".join(f"{k}=?" for k in changes)
        params = list(changes.values())
        if "content" in changes:
            assignments += ", embedding=?"
            params.append(to_blob(self._embedder.embed_passage(changes["content"])))
        with self._db.tx() as conn:
            conn.execute(
                f"UPDATE memories SET {assignments}, updated_at=? WHERE id=? AND workspace_id=?",
                (*params, utcnow_iso(), memory_id, workspace_id),
            )
            self._db.audit(
                conn,
                workspace_id=workspace_id,
                actor=actor,
                action="updated",
                target_type="memory",
                target_id=memory_id,
                source_message_id=source_message_id,
                before=before,
                after=changes,
            )
        self._changed(memory_id, workspace_id)
        return {"before": before, "after": changes}

    def soft_delete(self, memory_id: int, workspace_id: str, *, actor: str) -> bool:
        current = self.get(memory_id, workspace_id)
        if not current:
            return False
        with self._db.tx() as conn:
            conn.execute(
                "UPDATE memories SET deleted_at=?, embedding=NULL WHERE id=? AND workspace_id=?",
                (utcnow_iso(), memory_id, workspace_id),
            )
            self._db.audit(
                conn,
                workspace_id=workspace_id,
                actor=actor,
                action="deleted",
                target_type="memory",
                target_id=memory_id,
                before={"content": current["content"], "kind": current["kind"]},
            )
        self._changed(memory_id, workspace_id)
        return True

    def history(self, memory_id: int, workspace_id: str) -> list[dict]:
        with self._db.read() as conn:
            cur = conn.execute(
                "SELECT * FROM memories WHERE id=? AND workspace_id=?", (memory_id, workspace_id)
            ).fetchone()
            if not cur:
                return []
            seen = {cur["id"]}
            while cur["supersedes_id"] and cur["supersedes_id"] not in seen:
                prev = conn.execute("SELECT * FROM memories WHERE id=?", (cur["supersedes_id"],)).fetchone()
                if not prev:
                    break
                cur = prev
                seen.add(cur["id"])
            chain = [row_to_dict(cur)]
            while cur["superseded_by"]:
                nxt = conn.execute("SELECT * FROM memories WHERE id=?", (cur["superseded_by"],)).fetchone()
                if not nxt or nxt["id"] in {c["id"] for c in chain}:
                    break
                cur = nxt
                chain.append(row_to_dict(cur))
        return [c for c in chain if not c.get("deleted_at")]

    def changes_log(self, memory_id: int) -> list[dict]:
        with self._db.read() as conn:
            rows = conn.execute(
                """SELECT at, actor, action, before, after FROM audit_log
                   WHERE target_type='memory' AND target_id=? ORDER BY id""",
                (memory_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def most_similar(self, workspace_id: str, vec: np.ndarray, kinds: tuple[str, ...]) -> tuple[dict | None, float]:
        placeholders = ",".join("?" * len(kinds))
        with self._db.read() as conn:
            rows = conn.execute(
                f"""SELECT id, kind, content, status, embedding FROM memories
                    WHERE workspace_id=? AND deleted_at IS NULL AND embedding IS NOT NULL
                    AND kind IN ({placeholders}) AND status NOT IN ('superseded','cancelled')""",
                (workspace_id, *kinds),
            ).fetchall()
        best, best_score = None, -1.0
        for r in rows:
            score = float(np.dot(vec, from_blob(r["embedding"])))
            if score > best_score:
                best, best_score = row_to_dict(r), score
        return best, best_score

    def active_task_ids(self) -> dict[str, list[int]]:
        with self._db.read() as conn:
            rows = conn.execute(
                """SELECT workspace_id, id FROM memories WHERE deleted_at IS NULL
                   AND kind IN ('task', 'commitment') AND status IN ('open', 'in_progress', 'blocked')
                   AND due_at IS NOT NULL"""
            ).fetchall()
        by_workspace: dict[str, list[int]] = {}
        for r in rows:
            by_workspace.setdefault(r["workspace_id"], []).append(r["id"])
        return by_workspace

    def projects(self, workspace_id: str) -> list[str]:
        with self._db.read() as conn:
            rows = conn.execute(
                """SELECT DISTINCT project FROM memories
                   WHERE workspace_id=? AND project IS NOT NULL AND deleted_at IS NULL""",
                (workspace_id,),
            ).fetchall()
        return sorted(r["project"] for r in rows)
