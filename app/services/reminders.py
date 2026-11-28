import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

from app.config import Settings
from app.core.clock import Clock
from app.domain import ACTIVE_TASK_STATUSES, is_trackable
from app.repositories.memories import MemoryRepository
from app.repositories.people import PeopleRepository
from app.repositories.reminders import ReminderRepository
from app.services.retrieval import RetrievalService

log = logging.getLogger(__name__)

POLICY_KINDS = ("pre_due", "due", "overdue", "escalate")
STALE_DUE_AFTER = timedelta(hours=12)


class Notifier(Protocol):
    def send_dm(self, workspace_id: str, user_id: str, text: str) -> tuple[str, str]: ...


@dataclass(frozen=True)
class PolicyStep:
    kind: str
    offset: timedelta
    audience: Literal["owner", "requester"]


def parse_policy(policy: str, escalate_after_hours: int) -> list[PolicyStep]:
    steps = []
    for token in filter(None, (t.strip() for t in policy.split(","))):
        m = re.fullmatch(r"([+-]?\d+)h", token)
        if not m:
            raise ValueError(f"Invalid reminder policy step {token!r}; expected e.g. -24h, 0h, +24h")
        hours = int(m.group(1))
        kind = "pre_due" if hours < 0 else "due" if hours == 0 else "overdue"
        steps.append(PolicyStep(kind, timedelta(hours=hours), "owner"))
    if escalate_after_hours > 0:
        steps.append(PolicyStep("escalate", timedelta(hours=escalate_after_hours), "requester"))
    return steps


def to_utc(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


class ReminderService:
    """Deterministic follow-through: the LLM never decides when or whether a reminder is sent."""

    def __init__(
        self,
        *,
        settings: Settings,
        clock: Clock,
        reminders: ReminderRepository,
        memories: MemoryRepository,
        people: PeopleRepository,
        retrieval: RetrievalService,
    ):
        self._clock = clock
        self._reminders = reminders
        self._memories = memories
        self._people = people
        self._retrieval = retrieval
        self._policy = parse_policy(settings.reminder_policy, settings.escalate_after_hours)
        self._quiet = self._parse_quiet_hours(settings.quiet_hours)

    def sync(self, memory_id: int, workspace_id: str) -> None:
        """Recompute policy reminders for a memory after any change to it."""
        memory = self._memories.get(memory_id, workspace_id, include_deleted=True)
        pending = self._reminders.pending_for(memory_id)
        if not self._is_followable(memory):
            reason = "task closed" if memory and not memory.get("deleted_at") else "memory deleted"
            self._reminders.cancel([r["id"] for r in pending], reason, actor="reminders")
            return

        desired = {(r["kind"], r["recipient_id"], r["scheduled_at"]): r for r in self._desired(memory)}
        stale = [
            r["id"]
            for r in pending
            if r["kind"] in POLICY_KINDS and (r["kind"], r["recipient_id"], r["scheduled_at"]) not in desired
        ]
        self._reminders.cancel(stale, "rescheduled", actor="reminders")
        for spec in desired.values():
            self._reminders.upsert_pending(workspace_id=workspace_id, memory_id=memory_id, **spec)

    def backfill(self, workspace_id: str, memory_ids: list[int]) -> None:
        for memory_id in memory_ids:
            self.sync(memory_id, workspace_id)

    def schedule(self, memory: dict, when: datetime, *, recipient_id: str, note: str | None, created_by: str) -> dict:
        self._reminders.upsert_pending(
            workspace_id=memory["workspace_id"],
            memory_id=memory["id"],
            recipient_id=recipient_id,
            kind="explicit",
            scheduled_at=to_utc(when),
            note=note,
            created_by=created_by,
        )
        return {"memory_id": memory["id"], "recipient": recipient_id, "at": self._clock.human(when.isoformat())}

    def cancel_for(self, memory_id: int, *, actor: str) -> int:
        return self._reminders.cancel(
            [r["id"] for r in self._reminders.pending_for(memory_id)], "cancelled by user", actor=actor
        )

    def run_due(self, notifier: Notifier) -> list[dict]:
        now = self._clock.now()
        outcomes = []
        for reminder in self._reminders.due(to_utc(now)):
            if not self._reminders.claim(reminder["id"]):
                continue
            memory = self._memories.get(reminder["memory_id"], reminder["workspace_id"], include_deleted=True)
            skip_reason = self.evaluate(reminder, memory, now)
            if skip_reason:
                self._reminders.mark_skipped(reminder["id"], skip_reason)
                outcomes.append({"id": reminder["id"], "outcome": "skipped", "reason": skip_reason})
                continue
            try:
                channel, ts = notifier.send_dm(
                    reminder["workspace_id"], reminder["recipient_id"], self.compose(reminder, memory)
                )
                self._reminders.mark_sent(reminder["id"], channel, ts)
                outcomes.append({"id": reminder["id"], "outcome": "sent"})
            except Exception as e:
                log.exception("reminder %s failed to send", reminder["id"])
                self._reminders.mark_failed(reminder["id"], str(e))
                outcomes.append({"id": reminder["id"], "outcome": "failed", "reason": str(e)})
        return outcomes

    def evaluate(self, reminder: dict, memory: dict | None, now: datetime) -> str | None:
        """Returns why the reminder should not be sent, or None to send it."""
        if not memory or memory.get("deleted_at"):
            return "memory deleted"
        if is_trackable(memory["kind"]) and memory["status"] not in ACTIVE_TASK_STATUSES:
            return f"task is {memory['status']}"
        due = self._clock.parse(memory.get("due_at"))
        if reminder["kind"] == "pre_due" and due and now >= due:
            return "deadline already passed"
        if reminder["kind"] == "due" and due and now > due + STALE_DUE_AFTER:
            return "stale"
        if reminder["kind"] in ("pre_due", "due", "overdue") and reminder["recipient_id"] != memory.get("owner_id"):
            return "owner changed"
        return None

    def compose(self, reminder: dict, memory: dict) -> str:
        ws, kind = memory["workspace_id"], reminder["kind"]
        ref = f"*{memory['content']}* [#{memory['id']}]"
        due = self._clock.human(memory.get("due_at")) if memory.get("due_at") else None
        source = self._retrieval.source_info(memory)
        link = f" (<{source['permalink']}|original message>)" if source.get("permalink") else ""
        requester = memory.get("creator_id")
        origin = ""
        if requester and requester != memory.get("owner_id"):
            origin = f"Requested by {self._people.name_of(ws, requester)} in {source.get('channel') or 'Slack'}{link}. "
        elif link:
            origin = f"From {source.get('channel') or 'Slack'}{link}. "
        reply_hint = "Reply here with *done*, a new date, or what's blocking you."

        if kind == "pre_due":
            return f"⏰ Heads-up: {ref} is due *{due}*.\n_{origin}{reply_hint}_"
        if kind == "due":
            return f"📌 Reminder: {ref} is due *now* ({due}).\n_{origin}{reply_hint}_"
        if kind == "overdue":
            return f"⚠️ Follow-up: {ref} was due *{due}* and isn't marked done yet.\n_{origin}{reply_hint}_"
        if kind == "escalate":
            owner = self._people.name_of(ws, memory.get("owner_id"))
            status = memory["status"].replace("_", " ")
            return (
                f"🔔 FYI: {ref}, owned by {owner}, was due *{due}* and is still *{status}*. "
                f"{owner} has already been reminded.{link}"
            )
        note = reminder.get("note") or memory["content"]
        due_part = f" It's due *{due}*." if due else ""
        return f"🔔 Reminder: {note} [#{memory['id']}].{due_part}\n_{origin}{reply_hint}_"

    def describe(self, reminder: dict) -> dict:
        ws = reminder["workspace_id"]
        when = reminder["sent_at"] if reminder["status"] == "sent" else reminder["scheduled_at"]
        return {
            "reminder_id": reminder["id"],
            "memory_id": reminder["memory_id"],
            "kind": reminder["kind"],
            "to": self._people.name_of(ws, reminder["recipient_id"]),
            "status": reminder["status"],
            "when": self._clock.human(when),
            "note": reminder.get("note"),
            "reason": reminder.get("error"),
        }

    def history(self, memory_id: int) -> list[dict]:
        return [self.describe(r) for r in self._reminders.for_memory(memory_id) if r["status"] != "cancelled"]

    def upcoming(self, workspace_id: str, recipient_id: str | None = None) -> list[dict]:
        return [self.describe(r) for r in self._reminders.upcoming(workspace_id, recipient_id)]

    def recently_sent(self, workspace_id: str, recipient_id: str | None, hours: int = 72) -> list[dict]:
        since = to_utc(self._clock.now() - timedelta(hours=hours))
        return [self.describe(r) for r in self._reminders.recently_sent(workspace_id, recipient_id, since)]

    def last_sent(self, memory_id: int) -> dict | None:
        sent = [r for r in self._reminders.for_memory(memory_id) if r["status"] == "sent"]
        return self.describe(max(sent, key=lambda r: r["sent_at"])) if sent else None

    def _is_followable(self, memory: dict | None) -> bool:
        return bool(
            memory
            and not memory.get("deleted_at")
            and is_trackable(memory["kind"])
            and memory["status"] in ACTIVE_TASK_STATUSES
        )

    def _desired(self, memory: dict) -> list[dict]:
        due = self._clock.parse(memory.get("due_at"))
        owner, requester = memory.get("owner_id"), memory.get("creator_id")
        if not due or not owner:
            return []
        now = self._clock.now()
        specs = []
        for step in self._policy:
            recipient = owner if step.audience == "owner" else requester
            if not recipient or (step.audience == "requester" and recipient == owner):
                continue
            when = self._outside_quiet_hours(due + step.offset)
            if when <= now:
                continue
            specs.append({"recipient_id": recipient, "kind": step.kind, "scheduled_at": to_utc(when)})
        return specs

    @staticmethod
    def _parse_quiet_hours(value: str) -> tuple[int, int] | None:
        m = re.fullmatch(r"\s*(\d{1,2})\s*-\s*(\d{1,2})\s*", value or "")
        return (int(m.group(1)), int(m.group(2))) if m else None

    def _outside_quiet_hours(self, when: datetime) -> datetime:
        if not self._quiet:
            return when
        start, end = self._quiet
        local = when.astimezone(self._clock.tz)
        in_quiet = (local.hour >= start or local.hour < end) if start > end else (start <= local.hour < end)
        if not in_quiet:
            return when
        resume = local.replace(hour=end, minute=0, second=0, microsecond=0)
        return resume if resume > local else resume + timedelta(days=1)
