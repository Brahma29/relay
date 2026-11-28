from datetime import timedelta

from pydantic_ai.models.function import FunctionModel

from tests.conftest import WS, make_container
from tests.test_assistant import ScriptedModel, text, tool_call


class FakeNotifier:
    def __init__(self, fail_times: int = 0):
        self.sent: list[tuple[str, str]] = []
        self._fail_times = fail_times

    def send_dm(self, workspace_id: str, user_id: str, text: str) -> tuple[str, str]:
        if self._fail_times:
            self._fail_times -= 1
            raise RuntimeError("slack down")
        self.sent.append((user_id, text))
        return "D1", f"{len(self.sent)}.0"


def add_task(c, *, due_in: timedelta | None = timedelta(days=3), status: str = "open", owner: str = "U2") -> int:
    due = c.clock.normalize((c.clock.now() + due_in).isoformat()) if due_in else None
    return c.memories.create(
        workspace_id=WS,
        kind="task",
        content="Finish the client proposal",
        status=status,
        actor="test",
        owner_id=owner,
        creator_id="U1",
        due_at=due,
    )


def pending(c, memory_id: int) -> list[tuple[str, str]]:
    return [(r["kind"], r["recipient_id"]) for r in c.reminders._reminders.pending_for(memory_id)]


def advance_to(c, memory_id: int, offset: timedelta) -> None:
    due = c.clock.parse(c.memories.get(memory_id, WS)["due_at"])
    c.clock.advance(due + offset - c.clock.now())


def test_open_task_gets_policy_reminders(container):
    task = add_task(container)
    assert pending(container, task) == [("pre_due", "U2"), ("due", "U2"), ("overdue", "U2"), ("escalate", "U1")]


def test_unconfirmed_or_undated_tasks_get_no_reminders(container):
    assert pending(container, add_task(container, status="unconfirmed")) == []
    assert pending(container, add_task(container, due_in=None)) == []


def test_only_future_steps_are_scheduled(container):
    task = add_task(container, due_in=timedelta(hours=2))
    assert [k for k, _ in pending(container, task)] == ["due", "overdue", "escalate"]


def test_reschedule_replaces_pending_reminders(container):
    task = add_task(container)
    before = {(r["kind"], r["scheduled_at"]) for r in container.reminders._reminders.pending_for(task)}
    new_due = container.clock.normalize((container.clock.now() + timedelta(days=5)).isoformat())
    container.memories.update(task, WS, {"due_at": new_due}, actor="test")
    after = {(r["kind"], r["scheduled_at"]) for r in container.reminders._reminders.pending_for(task)}
    assert len(after) == 4 and before.isdisjoint(after)


def test_completing_or_deleting_cancels_reminders(container):
    done = add_task(container)
    container.memories.update(done, WS, {"status": "done"}, actor="test")
    deleted = add_task(container)
    container.memories.soft_delete(deleted, WS, actor="test")
    assert pending(container, done) == [] and pending(container, deleted) == []


def test_due_reminder_is_sent_once_with_context(container):
    task = add_task(container)
    notifier = FakeNotifier()
    advance_to(container, task, -timedelta(hours=23))

    assert [o["outcome"] for o in container.reminders.run_due(notifier)] == ["sent"]
    assert container.reminders.run_due(notifier) == []
    user, message = notifier.sent[0]
    assert user == "U2" and f"[#{task}]" in message and "Finish the client proposal" in message
    assert "Requested by Brahma Swami" in message
    container.clock.reset()


def test_irrelevant_reminders_are_skipped_after_downtime(container):
    task = add_task(container)
    notifier = FakeNotifier()
    advance_to(container, task, timedelta(hours=25))

    outcomes = {o["outcome"] for o in container.reminders.run_due(notifier)}
    kinds_sent = [m.split(":")[0] for _, m in notifier.sent]
    assert outcomes == {"skipped", "sent"}
    assert len(notifier.sent) == 1 and kinds_sent[0].startswith("⚠️ Follow-up")
    container.clock.reset()


def test_status_is_rechecked_before_sending(container):
    task = add_task(container)
    advance_to(container, task, timedelta(minutes=1))
    with container.db.tx() as conn:
        conn.execute("UPDATE memories SET status='done' WHERE id=?", (task,))
    notifier = FakeNotifier()
    assert all(o["outcome"] == "skipped" for o in container.reminders.run_due(notifier))
    assert notifier.sent == []
    container.clock.reset()


def test_failed_sends_retry_then_give_up(container):
    task = add_task(container, due_in=timedelta(hours=2))
    advance_to(container, task, timedelta(minutes=1))
    flaky = FakeNotifier(fail_times=1)
    assert [o["outcome"] for o in container.reminders.run_due(flaky)] == ["failed"]
    assert [o["outcome"] for o in container.reminders.run_due(flaky)] == ["sent"]

    task2 = add_task(container, due_in=timedelta(minutes=30))
    advance_to(container, task2, timedelta(minutes=1))
    down = FakeNotifier(fail_times=99)
    for _ in range(4):
        container.reminders.run_due(down)
    statuses = [r["status"] for r in container.reminders._reminders.for_memory(task2) if r["kind"] == "due"]
    assert statuses == ["failed"]
    container.clock.reset()


def test_moving_deadline_back_revives_cancelled_reminders(container):
    task = add_task(container)
    original = container.memories.get(task, WS)["due_at"]
    later = container.clock.normalize((container.clock.now() + timedelta(days=6)).isoformat())
    container.memories.update(task, WS, {"due_at": later}, actor="test")
    container.memories.update(task, WS, {"due_at": original}, actor="test")
    assert len(pending(container, task)) == 4


def test_quiet_hours_defer_reminders(tmp_path):
    c = make_container(tmp_path, quiet_hours="22-8", escalate_after_hours=0)
    due = (c.clock.now() + timedelta(days=3)).replace(hour=23, minute=0, second=0, microsecond=0)
    task = c.memories.create(
        workspace_id=WS,
        kind="task",
        content="Late task",
        status="open",
        actor="t",
        owner_id="U2",
        due_at=c.clock.normalize(due.isoformat()),
    )
    times = {r["kind"]: c.clock.parse(r["scheduled_at"]) for r in c.reminders._reminders.pending_for(task)}
    assert times["due"].hour == 8 and times["due"].date() == (due + timedelta(days=1)).date()
    c.runner.close()


def test_assistant_schedules_and_cancels_explicit_reminders(container):
    task = add_task(container)
    at = (container.clock.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
    past = (container.clock.now() - timedelta(days=1)).isoformat()
    script = ScriptedModel(
        tool_call("schedule_reminder", memory_id=task, at=past),
        tool_call("schedule_reminder", memory_id=task, at=at, recipient="rahul", note="Proposal check-in"),
        text("Scheduled."),
    )
    with container.assistant.agent.override(model=FunctionModel(script)):
        container.assistant.answer(WS, "U1", "Remind Rahul tomorrow at 10 about the proposal")
    assert "in the past" in str(script.tool_returns()[0])
    assert ("explicit", "U2") in pending(container, task)

    script = ScriptedModel(tool_call("cancel_reminders", memory_id=task), text("Cancelled."))
    with container.assistant.agent.override(model=FunctionModel(script)):
        container.assistant.answer(WS, "U1", "Cancel that follow-up")
    assert pending(container, task) == []
    assert container.memories.get(task, WS)["status"] == "open"
