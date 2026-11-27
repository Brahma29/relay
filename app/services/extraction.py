import json
import logging
from typing import Literal

from pydantic import BaseModel, Field, field_validator
from pydantic_ai import Agent, ToolOutput
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from app.ai.embeddings import Embedder
from app.config import Settings
from app.core.async_runner import AsyncRunner
from app.core.clock import Clock
from app.domain import Kind, MemoryStatus, is_trackable
from app.repositories.channels import ChannelRepository
from app.repositories.memories import MemoryRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository
from app.services.prompts import EXTRACTOR_INSTRUCTIONS, EXTRACTOR_PROMPT
from app.services.retrieval import RetrievalService

log = logging.getLogger(__name__)

MIN_MESSAGE_LENGTH = 8


class Item(BaseModel):
    action: Literal["create", "update"] = Field(
        default="create",
        description='"update" when the message changes an item listed under EXISTING MEMORY (set target_id); '
        'otherwise "create".',
    )
    kind: Kind
    content: str = Field(default="", description="Standalone sentence with names resolved and no dates.")
    owner_id: str | None = Field(default=None, description="Slack user ID from the roster of the responsible person.")
    project: str | None = Field(default=None, description="Short canonical project name.")
    due_at: str | None = Field(default=None, description="ISO 8601 date or datetime with UTC offset.")
    status: MemoryStatus | None = None
    rationale: str | None = Field(default=None, description="Why a decision was made, if stated.")
    confidence: float = Field(default=0.5, ge=0, le=1, description="How sure you are this is a real, intended item.")
    supersedes_id: int | None = Field(default=None, description="Id of the existing decision a new decision replaces.")
    target_id: int | None = Field(
        default=None, description="Id of the existing memory to change when action is update."
    )

    @field_validator("owner_id", "project", "due_at", "status", "rationale", mode="before")
    @classmethod
    def _blank_to_none(cls, v):
        if isinstance(v, str) and v.strip().lower() in ("", "null", "none", "unknown", "n/a"):
            return None
        return v


class Extraction(BaseModel):
    items: list[Item] = Field(default=[], description="Empty when the message holds nothing worth remembering.")


class ExtractionService:
    def __init__(
        self,
        *,
        model: Model,
        runner: AsyncRunner,
        settings: Settings,
        clock: Clock,
        embedder: Embedder,
        memories: MemoryRepository,
        messages: MessageRepository,
        channels: ChannelRepository,
        people: PeopleRepository,
        retrieval: RetrievalService,
    ):
        self._runner = runner
        self._settings = settings
        self._clock = clock
        self._embedder = embedder
        self._memories = memories
        self._messages = messages
        self._channels = channels
        self._people = people
        self._retrieval = retrieval
        self._agent = Agent(
            model,
            # Native JSON-schema output via OpenRouter drops optional fields; tool-call output keeps them.
            output_type=ToolOutput(Extraction),
            instructions=EXTRACTOR_INSTRUCTIONS,
            model_settings=ModelSettings(temperature=0.0),
            retries=2,
        )

    def process_message(self, msg: dict) -> list[dict]:
        try:
            if len((msg.get("text") or "").strip()) < MIN_MESSAGE_LENGTH:
                self._messages.mark_processed(msg["id"])
                return []
            extraction = self._runner.run(self._agent.run(self.build_prompt(msg))).output
            results = self.apply(msg, extraction)
            self._messages.mark_processed(msg["id"])
            log.info("msg %s → %s", msg["id"], results)
            return results
        except Exception as e:
            log.exception("extraction failed for message %s", msg.get("id"))
            self._messages.mark_processed(msg["id"], error=str(e))
            return []

    def build_prompt(self, msg: dict) -> str:
        ws = msg["workspace_id"]
        context = self._messages.recent_context(ws, msg["channel_id"], msg["ts"], msg.get("thread_ts"))
        existing = [
            json.dumps(
                {
                    "id": m["id"],
                    "kind": m["kind"],
                    "content": m["content"],
                    "status": m["status"],
                    "owner_id": m.get("owner_id"),
                    "due_at": m.get("due_at"),
                    "project": m.get("project"),
                }
            )
            for m in self._existing_memory(ws, msg.get("text") or "")
        ]
        return EXTRACTOR_PROMPT.format(
            now=self._clock.now(),
            tz=self._settings.tz_name,
            channel=self._channels.display_name(ws, msg["channel_id"]),
            roster=self._people.roster_text(ws),
            projects=", ".join(self._memories.projects(ws)) or "(none)",
            existing="\n".join(existing) or "(none)",
            context="\n".join(self._format_message(ws, m) for m in context) or "(none)",
            message=self._format_message(ws, msg),
        )

    def apply(self, msg: dict, extraction: Extraction) -> list[dict]:
        results = []
        for item in extraction.items:
            try:
                result = self._apply_update(msg, item) if item.action == "update" else self._apply_create(msg, item)
                if result:
                    results.append(result)
            except Exception:
                log.exception("failed to apply item %s", item)
        return results

    def _format_message(self, ws: str, m: dict) -> str:
        return f"[{self._people.name_of(ws, m.get('user_id'))} ({m.get('user_id')})]: {m.get('text') or ''}"

    def _existing_memory(self, ws: str, text: str) -> list[dict]:
        seen, out = set(), []

        def add(memory: dict) -> None:
            if memory["id"] not in seen:
                seen.add(memory["id"])
                out.append(memory)

        for m in self._retrieval.list_tasks(ws, limit=30):
            add(m)
        for m in self._retrieval.search(ws, text, limit=12, min_score=0.3):
            add(m)
        for m in self._retrieval.recent(ws, kinds=["decision"], limit=10):
            if m["status"] in ("proposed", "accepted"):
                add(m)
        return out

    def _owner(self, ws: str, item: Item) -> str | None:
        return item.owner_id if self._people.known(ws, item.owner_id) else None

    def _apply_update(self, msg: dict, item: Item) -> dict | None:
        ws = msg["workspace_id"]
        target = self._memories.get(item.target_id, ws) if item.target_id else None
        if not target:
            log.info("update target %s not found; skipping", item.target_id)
            return None
        changes = {}
        if item.status and item.status != target["status"]:
            changes["status"] = item.status
        due = self._clock.normalize(item.due_at)
        if due and due != target.get("due_at"):
            changes["due_at"] = due
            if target["status"] == "unconfirmed":
                changes.setdefault("status", "open")
        owner_id = self._owner(ws, item)
        if owner_id and owner_id != target.get("owner_id"):
            changes["owner_id"] = owner_id
        if not changes or not self._memories.update(
            target["id"], ws, changes, actor="extractor", source_message_id=msg["id"]
        ):
            return None
        return {
            "op": "updated",
            "memory_id": target["id"],
            "kind": target["kind"],
            "status": changes.get("status", target["status"]),
        }

    def _apply_create(self, msg: dict, item: Item) -> dict | None:
        ws = msg["workspace_id"]
        content = item.content.strip()
        if not content:
            return None
        vec = self._embedder.embed_passage(content)
        supersedes = self._superseded_decision(ws, item)
        if not supersedes:
            dup, score = self._memories.most_similar(ws, vec, (item.kind,))
            if dup and score >= self._settings.dedupe_similarity:
                log.info("dedup: %r ~ #%s (%.3f)", content, dup["id"], score)
                return {"op": "duplicate", "memory_id": dup["id"], "kind": dup["kind"], "status": dup["status"]}
        owner_id = self._owner(ws, item)
        status = self._initial_status(item, owner_id)
        memory_id = self._memories.create(
            workspace_id=ws,
            kind=item.kind,
            content=content,
            status=status,
            actor="extractor",
            owner_id=owner_id,
            creator_id=msg.get("user_id"),
            project=item.project,
            due_at=self._clock.normalize(item.due_at),
            rationale=item.rationale,
            confidence=item.confidence,
            supersedes_id=supersedes,
            source_message_id=msg["id"],
            channel_id=msg["channel_id"],
            vec=vec,
        )
        return {"op": "created", "memory_id": memory_id, "kind": item.kind, "status": status}

    def _superseded_decision(self, ws: str, item: Item) -> int | None:
        if item.kind != "decision" or not item.supersedes_id:
            return None
        old = self._memories.get(item.supersedes_id, ws)
        if old and old["kind"] == "decision" and old["status"] != "superseded":
            return old["id"]
        return None

    def _initial_status(self, item: Item, owner_id: str | None) -> str:
        if is_trackable(item.kind):
            if item.status in ("done", "cancelled", "in_progress", "blocked"):
                return item.status
            confident = item.confidence >= self._settings.task_confidence_threshold
            return "open" if owner_id and confident else "unconfirmed"
        if item.kind == "decision":
            return item.status if item.status in ("proposed", "accepted", "rejected") else "proposed"
        return "active"
