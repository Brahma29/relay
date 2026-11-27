from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.services.extraction import Extraction, Item
from tests.conftest import WS


class ScriptedModel:
    """Replies with a fixed sequence of responses and records what the agent sent back each turn."""

    def __init__(self, *responses: ModelResponse):
        self._responses = list(responses)
        self.requests: list[ModelMessage] = []

    def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.requests.append(messages[-1])
        return self._responses.pop(0)

    def tool_returns(self) -> list:
        return [p.content for r in self.requests for p in r.parts if isinstance(p, ToolReturnPart)]


def tool_call(name: str, **args) -> ModelResponse:
    return ModelResponse(parts=[ToolCallPart(name, args)])


def text(content: str) -> ModelResponse:
    return ModelResponse(parts=[TextPart(content)])


def seed_task(container, post) -> int:
    msg = post("100.0001", "U1", "Rahul, can you finish the client proposal by Friday?")
    results = container.extraction.apply(
        msg,
        Extraction(items=[Item(kind="task", content="Finish the client proposal", owner_id="U2", confidence=0.9)]),
    )
    return results[0]["memory_id"]


def ask(container, script: ScriptedModel, question: str, user: str = "U1") -> str:
    with container.assistant.agent.override(model=FunctionModel(script)):
        return container.assistant.answer(WS, user, question)


def test_answers_with_tool_results_and_linked_citations(container, post):
    task_id = seed_task(container, post)
    script = ScriptedModel(tool_call("list_tasks", owner="rahul"), text(f"Rahul owes the proposal [#{task_id}]."))

    reply = ask(container, script, "What is Rahul working on?")

    returned = script.tool_returns()[0]
    assert [t["id"] for t in returned["tasks"]] == [task_id]
    assert f"<https://demo.slack.com/archives/C1/p1000001|[#{task_id}]>" in reply


def test_invalid_status_is_sent_back_to_the_model_and_nothing_changes(container, post):
    task_id = seed_task(container, post)
    script = ScriptedModel(
        tool_call("update_memory", memory_id=task_id, status="finished"),
        text("Sorry, I could not update that."),
    )

    ask(container, script, "Mark the proposal finished")

    assert "literal_error" in str(script.tool_returns()[0])
    assert container.memories.get(task_id, WS)["status"] == "open"


def test_status_must_match_memory_kind(container, post):
    task_id = seed_task(container, post)
    script = ScriptedModel(
        tool_call("update_memory", memory_id=task_id, status="accepted"),
        tool_call("update_memory", memory_id=task_id, status="done"),
        text("Marked as done."),
    )

    ask(container, script, "The proposal is done")

    assert "cannot have status 'accepted'" in str(script.tool_returns()[0])
    assert container.memories.get(task_id, WS)["status"] == "done"


def test_create_task_for_me_and_forget_it(container):
    script = ScriptedModel(
        tool_call("create_task", title="Send invoice to Acme", owner="me", due_at="2026-12-01"),
        text("Tracked."),
    )
    ask(container, script, "Track: send invoice to Acme by Dec 1", user="U2")
    created = script.tool_returns()[0]["created"]
    task = container.memories.get(created["id"], WS)
    assert task["owner_id"] == "U2" and task["due_at"].startswith("2026-12-01T17:00")

    script = ScriptedModel(tool_call("forget_memory", memory_id=created["id"]), text("Forgotten."))
    ask(container, script, f"Forget #{created['id']}")
    assert container.memories.get(created["id"], WS) is None


def test_unknown_person_is_reported_not_crashed(container):
    script = ScriptedModel(tool_call("list_tasks", owner="nobody"), text("I don't know who that is."))
    assert ask(container, script, "What is Nobody doing?") == "I don't know who that is."
    assert "No person matching" in script.tool_returns()[0]["error"]
