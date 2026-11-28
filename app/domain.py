from typing import Literal, get_args

Kind = Literal["fact", "decision", "task", "commitment", "event"]
TaskStatus = Literal["unconfirmed", "open", "in_progress", "blocked", "done", "cancelled"]
DecisionStatus = Literal["proposed", "accepted", "rejected", "superseded"]
NoteStatus = Literal["active"]
MemoryStatus = Literal[TaskStatus, DecisionStatus, NoteStatus]
MessageSource = Literal["channel", "dm", "bot"]
ReminderKind = Literal["pre_due", "due", "overdue", "escalate", "explicit"]

TRACKABLE_KINDS: tuple[str, ...] = ("task", "commitment")
OPEN_TASK_STATUSES: tuple[str, ...] = ("unconfirmed", "open", "in_progress", "blocked")
ACTIVE_TASK_STATUSES: tuple[str, ...] = ("open", "in_progress", "blocked")
HISTORICAL_STATUSES: tuple[str, ...] = ("superseded", "cancelled", "rejected")


def is_trackable(kind: str) -> bool:
    return kind in TRACKABLE_KINDS


def statuses_for(kind: str) -> tuple[str, ...]:
    if is_trackable(kind):
        return get_args(TaskStatus)
    if kind == "decision":
        return get_args(DecisionStatus)
    return get_args(NoteStatus)
