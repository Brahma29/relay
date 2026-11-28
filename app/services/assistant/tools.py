from typing import Literal

from pydantic_ai import ModelRetry, RunContext, Tool

from app.domain import Kind, MemoryStatus, TaskStatus, statuses_for
from app.services.assistant.deps import AssistantDeps

Ctx = RunContext[AssistantDeps]


class PersonNotFound(Exception):
    pass


def _person(ctx: Ctx, ref: str | None) -> str | None:
    if not ref:
        return None
    d = ctx.deps
    user_id, candidates = d.people.resolve(d.workspace_id, ref, d.user_id)
    if user_id:
        return user_id
    if candidates:
        names = ", ".join(d.people.name_of(d.workspace_id, c) for c in candidates)
        raise PersonNotFound(f"'{ref}' is ambiguous: {names}. Ask the user which one.")
    raise PersonNotFound(f"No person matching '{ref}'.")


def _due(ctx: Ctx, value: str | None) -> str | None:
    if not value:
        return None
    due = ctx.deps.clock.normalize(value)
    if not due:
        raise ModelRetry(
            f"Could not parse due_at {value!r}. Use ISO 8601, e.g. 2026-12-04 or 2026-12-04T10:00:00+05:30."
        )
    return due


def _describe(ctx: Ctx, memory_id: int) -> dict:
    d = ctx.deps
    return d.retrieval.describe(d.memories.get(memory_id, d.workspace_id), with_source=False)


def search_memory(
    ctx: Ctx,
    query: str,
    kinds: list[Kind] | None = None,
    project: str | None = None,
    owner: str | None = None,
    include_history: bool = False,
) -> dict:
    """Semantic search over organizational memory. Use for "what did we decide about X", "why", "what do you know about X".

    Args:
        query: What to look for, in natural language.
        kinds: Only return these kinds of memory.
        project: Only return memories for this project.
        owner: Only return memories owned by this person (name, Slack ID or "me").
        include_history: Also return superseded, rejected and cancelled items, for "what changed" questions.
    """
    try:
        owner_id = _person(ctx, owner)
    except PersonNotFound as e:
        return {"error": str(e)}
    d = ctx.deps
    rows = d.retrieval.search(
        d.workspace_id, query, kinds=kinds, owner_id=owner_id, project=project, include_history=include_history
    )
    return {"results": [d.retrieval.describe(r) for r in rows]}


def list_tasks(
    ctx: Ctx,
    owner: str | None = None,
    requested_by: str | None = None,
    status: TaskStatus | Literal["pending", "any"] = "pending",
    overdue_only: bool = False,
    due_before: str | None = None,
    project: str | None = None,
) -> dict:
    """List tasks and commitments. "Who is waiting on me" means owner="me"; "what am I waiting on" means requested_by="me".

    Args:
        owner: Person who must do the work (name, Slack ID or "me").
        requested_by: Person who asked for the work (name, Slack ID or "me").
        status: "pending" (default) means unconfirmed, open, in_progress or blocked; "any" means every status.
        overdue_only: Only return tasks past their due date.
        due_before: Only return tasks due before this ISO date or datetime.
        project: Only return tasks for this project.
    """
    try:
        owner_id, creator_id = _person(ctx, owner), _person(ctx, requested_by)
    except PersonNotFound as e:
        return {"error": str(e)}
    d = ctx.deps
    rows = d.retrieval.list_tasks(
        d.workspace_id,
        owner_id=owner_id,
        creator_id=creator_id,
        status=status,
        overdue_only=overdue_only,
        due_before=_due(ctx, due_before),
        project=project,
    )
    tasks = []
    for r in rows:
        task = d.retrieval.describe(r)
        if last := d.reminders.last_sent(r["id"]):
            task["last_reminder"] = f"{last['kind']} to {last['to']}, {last['when']}"
        tasks.append(task)
    return {"tasks": tasks}


def get_memory(ctx: Ctx, memory_id: int) -> dict:
    """Full details of one memory: its source message, decision history and change log.

    Args:
        memory_id: The memory id, as cited with [#id].
    """
    d = ctx.deps
    memory = d.memories.get(memory_id, d.workspace_id)
    if not memory:
        return {"error": f"memory #{memory_id} not found"}
    return {
        "memory": d.retrieval.describe(memory),
        "source": d.retrieval.source_info(memory),
        "history_chain": [
            d.retrieval.describe(h, with_source=False) for h in d.memories.history(memory_id, d.workspace_id)
        ],
        "change_log": d.memories.changes_log(memory_id)[-10:],
        "reminders": d.reminders.history(memory_id),
    }


def update_memory(
    ctx: Ctx,
    memory_id: int,
    status: MemoryStatus | None = None,
    due_at: str | None = None,
    owner: str | None = None,
    content: str | None = None,
    project: str | None = None,
) -> dict:
    """Change a memory the user referred to: mark a task done, move a deadline, reassign, correct wording,
    or confirm an unconfirmed task by setting status "open". Only call when the target is unambiguous.

    Args:
        memory_id: The memory to change.
        status: New status. Tasks: unconfirmed, open, in_progress, blocked, done, cancelled.
            Decisions: proposed, accepted, rejected. Facts and events: active.
        due_at: New deadline as an ISO date or datetime.
        owner: New owner (name, Slack ID or "me").
        content: Corrected wording.
        project: Corrected project name.
    """
    d = ctx.deps
    memory = d.memories.get(memory_id, d.workspace_id)
    if not memory:
        return {"error": f"memory #{memory_id} not found"}
    if status and status not in statuses_for(memory["kind"]):
        raise ModelRetry(
            f"A {memory['kind']} cannot have status {status!r}. Allowed: {', '.join(statuses_for(memory['kind']))}."
        )
    try:
        owner_id = _person(ctx, owner)
    except PersonNotFound as e:
        return {"error": str(e)}
    changes = {
        "status": status,
        "due_at": _due(ctx, due_at),
        "owner_id": owner_id,
        "content": content,
        "project": project,
    }
    result = d.memories.update(memory_id, d.workspace_id, {k: v for k, v in changes.items() if v}, actor=d.user_id)
    return {"updated": bool(result), "changes": result, "memory": _describe(ctx, memory_id)}


def create_task(
    ctx: Ctx, title: str, owner: str | None = None, due_at: str | None = None, project: str | None = None
) -> dict:
    """Create a task when the user explicitly asks to track something.

    Args:
        title: Standalone, actionable description of the work.
        owner: Who must do it (name, Slack ID or "me"). Defaults to the user.
        due_at: Deadline as an ISO date or datetime.
        project: Project name.
    """
    try:
        owner_id = _person(ctx, owner)
    except PersonNotFound as e:
        return {"error": str(e)}
    d = ctx.deps
    memory_id = d.memories.create(
        workspace_id=d.workspace_id,
        kind="task",
        content=title,
        status="open",
        actor=d.user_id,
        owner_id=owner_id or d.user_id,
        creator_id=d.user_id,
        project=project,
        due_at=_due(ctx, due_at),
        confidence=1.0,
    )
    return {"created": _describe(ctx, memory_id)}


def save_memory(
    ctx: Ctx,
    kind: Literal["fact", "decision", "event"],
    content: str,
    status: Literal["active", "proposed", "accepted"] | None = None,
    rationale: str | None = None,
    project: str | None = None,
    supersedes_id: int | None = None,
) -> dict:
    """Store a fact, decision or event the user explicitly asks you to remember.

    Args:
        kind: What kind of memory this is.
        content: Standalone statement with names resolved.
        status: For decisions, "proposed" or "accepted" (default). Ignored for facts and events.
        rationale: Why the decision was made, if given.
        project: Project name.
        supersedes_id: An existing decision this one replaces.
    """
    d = ctx.deps
    if kind == "decision":
        status = status if status in ("proposed", "accepted") else "accepted"
    else:
        status = "active"
    if supersedes_id:
        old = d.memories.get(supersedes_id, d.workspace_id)
        if not old or old["kind"] != "decision" or old["status"] == "superseded":
            raise ModelRetry(f"#{supersedes_id} is not an active decision, so it cannot be superseded.")
    memory_id = d.memories.create(
        workspace_id=d.workspace_id,
        kind=kind,
        content=content,
        status=status,
        actor=d.user_id,
        creator_id=d.user_id,
        project=project,
        rationale=rationale,
        confidence=1.0,
        supersedes_id=supersedes_id,
    )
    return {"saved": _describe(ctx, memory_id)}


def forget_memory(ctx: Ctx, memory_id: int) -> dict:
    """Delete a memory. Only call when the user explicitly asks to forget or delete a specific item.

    Args:
        memory_id: The memory to delete.
    """
    d = ctx.deps
    return {"deleted": d.memories.soft_delete(memory_id, d.workspace_id, actor=d.user_id)}


def schedule_reminder(ctx: Ctx, memory_id: int, at: str, recipient: str | None = None, note: str | None = None) -> dict:
    """Schedule a one-off reminder about a memory, e.g. "remind Rahul tomorrow at 10 about the proposal".

    Args:
        memory_id: The task or memory the reminder is about.
        at: When to send it, as an ISO date or datetime.
        recipient: Who gets the DM (name, Slack ID or "me"). Defaults to the task owner, else the user.
        note: Optional custom reminder text.
    """
    d = ctx.deps
    memory = d.memories.get(memory_id, d.workspace_id)
    if not memory:
        return {"error": f"memory #{memory_id} not found"}
    when = d.clock.parse(at)
    if not when:
        raise ModelRetry(f"Could not parse {at!r}. Use ISO 8601, e.g. 2026-12-04T10:00:00+05:30.")
    if when <= d.clock.now():
        raise ModelRetry(f"{at} is in the past. Current time is {d.clock.now():%Y-%m-%d %H:%M}.")
    try:
        recipient_id = _person(ctx, recipient) or memory.get("owner_id") or d.user_id
    except PersonNotFound as e:
        return {"error": str(e)}
    return {"scheduled": d.reminders.schedule(memory, when, recipient_id=recipient_id, note=note, created_by=d.user_id)}


def list_reminders(ctx: Ctx, recipient: str | None = None) -> dict:
    """List upcoming (not yet sent) reminders, optionally only those for one person.

    Args:
        recipient: Only reminders for this person (name, Slack ID or "me").
    """
    try:
        recipient_id = _person(ctx, recipient)
    except PersonNotFound as e:
        return {"error": str(e)}
    return {"upcoming": ctx.deps.reminders.upcoming(ctx.deps.workspace_id, recipient_id)}


def cancel_reminders(ctx: Ctx, memory_id: int) -> dict:
    """Cancel all pending reminders for a memory ("cancel that follow-up"). The task itself is unchanged.

    Args:
        memory_id: The task or memory whose pending reminders should be cancelled.
    """
    d = ctx.deps
    if not d.memories.get(memory_id, d.workspace_id):
        return {"error": f"memory #{memory_id} not found"}
    return {"cancelled": d.reminders.cancel_for(memory_id, actor=d.user_id)}


TOOLS = [
    Tool(fn)
    for fn in (
        search_memory,
        list_tasks,
        get_memory,
        update_memory,
        create_task,
        save_memory,
        forget_memory,
        schedule_reminder,
        list_reminders,
        cancel_reminders,
    )
]
