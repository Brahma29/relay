import numpy as np

from app.ai.embeddings import Embedder, from_blob
from app.core.clock import Clock
from app.core.database import Database, row_to_dict
from app.domain import HISTORICAL_STATUSES, OPEN_TASK_STATUSES, TRACKABLE_KINDS
from app.repositories.channels import ChannelRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository


def _placeholders(values) -> str:
    return ",".join("?" * len(values))


class RetrievalService:
    def __init__(
        self,
        db: Database,
        embedder: Embedder,
        clock: Clock,
        people: PeopleRepository,
        messages: MessageRepository,
        channels: ChannelRepository,
    ):
        self._db = db
        self._embedder = embedder
        self._clock = clock
        self._people = people
        self._messages = messages
        self._channels = channels

    def search(
        self,
        workspace_id: str,
        query: str,
        *,
        kinds: list[str] | None = None,
        owner_id: str | None = None,
        project: str | None = None,
        include_history: bool = False,
        limit: int = 8,
        min_score: float = 0.25,
    ) -> list[dict]:
        sql = ["SELECT * FROM memories WHERE workspace_id=? AND deleted_at IS NULL AND embedding IS NOT NULL"]
        params: list = [workspace_id]
        if kinds:
            sql.append(f"AND kind IN ({_placeholders(kinds)})")
            params += kinds
        if owner_id:
            sql.append("AND owner_id=?")
            params.append(owner_id)
        if project:
            sql.append("AND lower(project) LIKE ?")
            params.append(f"%{project.lower()}%")
        if not include_history:
            sql.append(f"AND status NOT IN ({_placeholders(HISTORICAL_STATUSES)})")
            params += HISTORICAL_STATUSES
        with self._db.read() as conn:
            rows = conn.execute(" ".join(sql), params).fetchall()
        if not rows:
            return []
        scores = np.stack([from_blob(r["embedding"]) for r in rows]) @ self._embedder.embed_query(query)
        results = []
        for i in np.argsort(-scores)[:limit]:
            if scores[i] < min_score:
                continue
            d = row_to_dict(rows[int(i)])
            d["score"] = round(float(scores[i]), 3)
            results.append(d)
        return results

    def list_tasks(
        self,
        workspace_id: str,
        *,
        owner_id: str | None = None,
        creator_id: str | None = None,
        status: str | None = None,
        overdue_only: bool = False,
        due_before: str | None = None,
        project: str | None = None,
        limit: int = 25,
    ) -> list[dict]:
        sql = [
            f"SELECT * FROM memories WHERE workspace_id=? AND deleted_at IS NULL AND kind IN ({_placeholders(TRACKABLE_KINDS)})"
        ]
        params: list = [workspace_id, *TRACKABLE_KINDS]
        if status in (None, "", "pending"):
            sql.append(f"AND status IN ({_placeholders(OPEN_TASK_STATUSES)})")
            params += OPEN_TASK_STATUSES
        elif status != "any":
            sql.append("AND status=?")
            params.append(status)
        if owner_id:
            sql.append("AND owner_id=?")
            params.append(owner_id)
        if creator_id:
            sql.append("AND creator_id=? AND owner_id IS NOT NULL AND owner_id != creator_id")
            params.append(creator_id)
        if project:
            sql.append("AND lower(project) LIKE ?")
            params.append(f"%{project.lower()}%")
        with self._db.read() as conn:
            rows = [row_to_dict(r) for r in conn.execute(" ".join(sql), params).fetchall()]

        now = self._clock.now()
        before = self._clock.parse(due_before) if due_before else None
        results = []
        for r in rows:
            due = self._clock.parse(r.get("due_at"))
            r["overdue"] = bool(due and due < now and r["status"] in OPEN_TASK_STATUSES)
            if overdue_only and not r["overdue"]:
                continue
            if before and not (due and due <= before):
                continue
            results.append(r)
        results.sort(key=lambda r: (r.get("due_at") is None, r.get("due_at") or "", r["id"]))
        return results[:limit]

    def recent(self, workspace_id: str, kinds: list[str] | None = None, limit: int = 10) -> list[dict]:
        sql = "SELECT * FROM memories WHERE workspace_id=? AND deleted_at IS NULL"
        params: list = [workspace_id]
        if kinds:
            sql += f" AND kind IN ({_placeholders(kinds)})"
            params += kinds
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self._db.read() as conn:
            return [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]

    def source_info(self, memory: dict) -> dict:
        msg = self._messages.get(memory["source_message_id"]) if memory.get("source_message_id") else None
        if not msg:
            return {"permalink": None, "said_by": None, "channel": None, "said_at": None}
        ws = memory["workspace_id"]
        return {
            "permalink": msg.get("permalink"),
            "said_by": self._people.name_of(ws, msg.get("user_id")),
            "channel": self._channels.display_name(ws, msg.get("channel_id")),
            "said_at": msg.get("created_at"),
            "quote": (msg.get("text") or "")[:300],
        }

    def describe(self, memory: dict, with_source: bool = True) -> dict:
        ws = memory["workspace_id"]
        d = {
            "id": memory["id"],
            "kind": memory["kind"],
            "content": memory["content"],
            "status": memory["status"],
            "project": memory.get("project"),
            "owner": self._people.name_of(ws, memory["owner_id"]) if memory.get("owner_id") else None,
            "creator": self._people.name_of(ws, memory["creator_id"]) if memory.get("creator_id") else None,
            "due": self._clock.human(memory["due_at"]) if memory.get("due_at") else None,
            "overdue": memory.get("overdue"),
            "rationale": memory.get("rationale"),
            "recorded_at": memory.get("created_at"),
            "supersedes": memory.get("supersedes_id"),
            "superseded_by": memory.get("superseded_by"),
        }
        if with_source:
            s = self.source_info(memory)
            d["source"] = {"said_by": s["said_by"], "channel": s["channel"], "quote": s.get("quote")}
        return {k: v for k, v in d.items() if v not in (None, "", False)}
