import logging
import re

from pydantic_ai import Agent, RunContext
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from app.core.async_runner import AsyncRunner
from app.core.clock import Clock
from app.repositories.memories import MemoryRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository
from app.services.assistant.deps import AssistantDeps
from app.services.assistant.tools import TOOLS
from app.services.prompts import ASSISTANT_INSTRUCTIONS
from app.services.reminders import ReminderService
from app.services.retrieval import RetrievalService

log = logging.getLogger(__name__)

MAX_MODEL_REQUESTS = 8
HISTORY_TURNS = 8
CITATION_RE = re.compile(r"\[#(\d+)\]")
TOO_MANY_STEPS = "Sorry, that took too many steps. Could you narrow the question?"


def _instructions(ctx: RunContext[AssistantDeps]) -> str:
    d = ctx.deps
    return ASSISTANT_INSTRUCTIONS.format(
        now=d.clock.now(),
        tz=d.clock.tz.key,
        user_name=d.people.name_of(d.workspace_id, d.user_id),
        user_id=d.user_id,
        roster=d.people.roster_text(d.workspace_id),
        recent_reminders=_recent_reminders(d),
    )


def _recent_reminders(d: AssistantDeps) -> str:
    sent = d.reminders.recently_sent(d.workspace_id, d.user_id)
    lines = [f"- [#{r['memory_id']}] {r['kind']} reminder sent {r['when']}" for r in sent]
    return "\n".join(lines) or "(none)"


class AssistantService:
    def __init__(
        self,
        *,
        model: Model,
        runner: AsyncRunner,
        clock: Clock,
        people: PeopleRepository,
        memories: MemoryRepository,
        messages: MessageRepository,
        retrieval: RetrievalService,
        reminders: ReminderService,
    ):
        self._runner = runner
        self._reminders = reminders
        self._clock = clock
        self._people = people
        self._memories = memories
        self._messages = messages
        self._retrieval = retrieval
        self.agent = Agent(
            model,
            deps_type=AssistantDeps,
            tools=TOOLS,
            instructions=_instructions,
            model_settings=ModelSettings(temperature=0.2),
            retries=2,
        )

    def answer(self, workspace_id: str, user_id: str, text: str, history: list[dict] | None = None) -> str:
        deps = AssistantDeps(
            workspace_id=workspace_id,
            user_id=user_id,
            clock=self._clock,
            people=self._people,
            memories=self._memories,
            retrieval=self._retrieval,
            reminders=self._reminders,
        )
        try:
            result = self._runner.run(
                self.agent.run(
                    text,
                    deps=deps,
                    message_history=self._to_model_messages(history or []),
                    usage_limits=UsageLimits(request_limit=MAX_MODEL_REQUESTS),
                )
            )
        except UsageLimitExceeded:
            return TOO_MANY_STEPS
        return self.linkify(result.output or "I couldn't come up with an answer.", workspace_id)

    def conversation_history(
        self, workspace_id: str, channel_id: str, thread_ts: str | None, before_ts: str, bot_user_id: str
    ) -> list[dict]:
        turns = self._messages.recent_context(workspace_id, channel_id, before_ts, thread_ts, limit=HISTORY_TURNS)
        return [
            {
                "role": "assistant" if m["source"] == "bot" or m.get("user_id") == bot_user_id else "user",
                "content": m.get("text") or "",
            }
            for m in turns
        ]

    def linkify(self, text: str, workspace_id: str) -> str:
        def replace(match: re.Match) -> str:
            memory = self._memories.get(int(match.group(1)), workspace_id, include_deleted=True)
            link = self._retrieval.source_info(memory).get("permalink") if memory else None
            return f"<{link}|[#{match.group(1)}]>" if link else match.group(0)

        return CITATION_RE.sub(replace, text)

    @staticmethod
    def _to_model_messages(history: list[dict]) -> list[ModelMessage]:
        while history and history[0]["role"] == "assistant":
            history = history[1:]
        return [
            ModelResponse(parts=[TextPart(content=h["content"])])
            if h["role"] == "assistant"
            else ModelRequest(parts=[UserPromptPart(content=h["content"])])
            for h in history
        ]
