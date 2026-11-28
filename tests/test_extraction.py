from app.services.extraction import Extraction, Item
from tests.conftest import WS

PROPOSAL = "Rahul, can you finish the client proposal by Friday? We need it before Monday's meeting."


def create_task(container, post):
    msg = post("100.0001", "U1", PROPOSAL)
    results = container.extraction.apply(
        msg,
        Extraction(
            items=[
                Item(
                    kind="task",
                    content="Rahul to finish the client proposal before Monday's meeting",
                    owner_id="U2",
                    due_at="2026-11-27",
                    project="Client Proposal",
                    confidence=0.9,
                ),
                Item(kind="event", content="Client meeting on Monday", due_at="2026-11-30", confidence=0.8),
            ]
        ),
    )
    return msg, results


def test_message_dedup_and_permalink(container, post):
    msg = post("100.0001", "U1", PROPOSAL)
    assert post("100.0001", "U1", "duplicate delivery") is None
    assert msg["permalink"] == "https://demo.slack.com/archives/C1/p1000001"


def test_confident_task_with_owner_is_tracked(container, post):
    _, results = create_task(container, post)
    assert results[0] == {"op": "created", "memory_id": results[0]["memory_id"], "kind": "task", "status": "open"}
    task = container.memories.get(results[0]["memory_id"], WS)
    assert task["due_at"].startswith("2026-11-27T17:00")


def test_vague_or_ownerless_task_stays_unconfirmed(container, post):
    msg = post("101.0", "U1", "we should maybe look at caching someday")
    results = container.extraction.apply(
        msg, Extraction(items=[Item(kind="task", content="Look at caching", owner_id="UNKNOWN", confidence=0.4)])
    )
    assert results[0]["status"] == "unconfirmed"
    assert container.memories.get(results[0]["memory_id"], WS)["owner_id"] is None


def test_duplicate_content_is_skipped(container, post):
    msg, _ = create_task(container, post)
    results = container.extraction.apply(
        msg,
        Extraction(
            items=[
                Item(
                    kind="task",
                    content="Rahul to finish the client proposal before Monday's meeting",
                    owner_id="U2",
                    confidence=0.9,
                )
            ]
        ),
    )
    assert results[0]["op"] == "duplicate"


def test_reply_reschedules_existing_task(container, post):
    _, created = create_task(container, post)
    task_id = created[0]["memory_id"]
    reply = post("102.0", "U2", "I need one more day, I'll finish Saturday morning")
    results = container.extraction.apply(
        reply,
        Extraction(items=[Item(action="update", kind="task", target_id=task_id, due_at="2026-11-28T10:00:00+05:30")]),
    )
    assert results[0]["op"] == "updated"
    assert container.memories.get(task_id, WS)["due_at"].startswith("2026-11-28T10:00")


def test_new_decision_supersedes_old_and_keeps_history(container, post):
    redis = container.extraction.apply(
        post("103.0", "U1", "We should use Redis for event delivery"),
        Extraction(items=[Item(kind="decision", content="Use Redis for event delivery", status="proposed")]),
    )[0]["memory_id"]
    postgres = container.extraction.apply(
        post("104.0", "U1", "Decided: moving to PostgreSQL notifications instead"),
        Extraction(
            items=[
                Item(
                    kind="decision",
                    content="Use PostgreSQL notifications for event delivery instead of Redis",
                    status="accepted",
                    rationale="fewer moving parts",
                    supersedes_id=redis,
                    confidence=0.95,
                )
            ]
        ),
    )[0]["memory_id"]

    assert container.memories.get(redis, WS)["status"] == "superseded"
    assert [h["id"] for h in container.memories.history(postgres, WS)] == [redis, postgres]
    assert [h["id"] for h in container.memories.history(redis, WS)] == [redis, postgres]

    query = "event delivery redis postgresql"
    assert [m["id"] for m in container.retrieval.search(WS, query, min_score=0)] == [postgres]
    assert redis in [m["id"] for m in container.retrieval.search(WS, query, include_history=True, min_score=0)]


def test_task_queries_and_overdue_via_demo_clock(container, post):
    _, created = create_task(container, post)
    task_id = created[0]["memory_id"]
    assert [t["id"] for t in container.retrieval.list_tasks(WS, owner_id="U2")] == [task_id]
    assert [t["id"] for t in container.retrieval.list_tasks(WS, creator_id="U1")] == [task_id]

    container.clock.advance(container.clock.parse("2026-12-31") - container.clock.now())
    assert [t["id"] for t in container.retrieval.list_tasks(WS, overdue_only=True)] == [task_id]
    container.clock.reset()


def test_invalid_llm_status_is_rejected_by_schema():
    import pydantic
    import pytest

    with pytest.raises(pydantic.ValidationError):
        Item(kind="task", content="x", status="finished")


def test_prompt_contains_roster_and_message(container, post):
    msg = post("105.0", "U1", PROPOSAL)
    prompt = container.extraction.build_prompt(msg)
    assert "U2: Rahul Sharma" in prompt
    assert PROPOSAL in prompt


def test_people_resolution(container):
    assert container.people.resolve(WS, "Rahul")[0] == "U2"
    assert container.people.resolve(WS, "<@U1>")[0] == "U1"
    assert container.people.resolve(WS, "me", "U2")[0] == "U2"


def test_swapped_slack_tokens_are_reported():
    from app.config import Settings

    settings = Settings(slack_bot_token="xapp-1", slack_app_token="xoxb-1", llm_base_url="u", llm_model="m")
    assert any("swapped" in p for p in settings.problems())
