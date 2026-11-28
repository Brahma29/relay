import os
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime

from app.ai.embeddings import Embedder
from app.config import Settings
from app.container import Container, build_container

WS = "TEVAL"
CHANNEL = "CEVAL"
PEOPLE = {"U1": "Brahma", "U2": "Rahul", "U3": "Priya"}
NOW = "2026-12-02T11:00:00+05:30"


@dataclass
class Ctx:
    c: Container
    _ts: int = 1000

    def say(self, user: str, text: str) -> list[dict]:
        self._ts += 1
        message_id = self.c.messages.store(
            workspace_id=WS,
            channel_id=CHANNEL,
            ts=f"{self._ts}.000100",
            thread_ts=None,
            user_id=user,
            text=text,
            source="channel",
        )
        return self.c.extraction.process_message(self.c.messages.get(message_id))

    def ask(self, user: str, question: str, history: list[dict] | None = None) -> str:
        return self.c.assistant.answer(WS, user, question, history)

    def task(self, content: str, owner: str, due: str, creator: str = "U1") -> int:
        return self.c.memories.create(
            workspace_id=WS,
            kind="task",
            content=content,
            status="open",
            actor="eval",
            owner_id=owner,
            creator_id=creator,
            due_at=self.c.clock.normalize(due),
            confidence=1.0,
        )

    def memories(self, kind: str | None = None, status: str | None = None) -> list[dict]:
        rows = self.c.retrieval.recent(WS, kinds=[kind] if kind else None, limit=200)
        return [m for m in rows if status is None or m["status"] == status]

    def find(self, *words: str, kind: str | None = None) -> list[dict]:
        return [m for m in self.memories(kind) if all(w.lower() in m["content"].lower() for w in words)]


@dataclass
class Scenario:
    id: str
    category: str
    title: str
    run: Callable[[Ctx], object]
    check: Callable[[Ctx, object], tuple[bool, str]]


@dataclass
class Result:
    scenario: Scenario
    passed: bool
    detail: str
    seconds: float
    error: str | None = None


@dataclass
class Suite:
    scenarios: list[Scenario] = field(default_factory=list)

    def add(self, id: str, category: str, title: str):
        def decorator(fn):
            run, check = fn()
            self.scenarios.append(Scenario(id, category, title, run, check))
            return fn

        return decorator


def fresh_context(settings: Settings, embedder: Embedder, model) -> Ctx:
    db = os.path.join(tempfile.mkdtemp(), "eval.db")
    c = build_container(replace(settings, db_path=db), embedder=embedder, model=model)
    c.people.upsert(WS, [{"id": uid, "name": n.lower(), "profile": {"real_name": n}} for uid, n in PEOPLE.items()])
    c.channels.enable(WS, CHANNEL, "product", "U1")
    c.messages.set_workspace_url("https://eval.slack.com")
    c.clock.advance(datetime.fromisoformat(NOW) - c.clock.now())
    return Ctx(c)


def run_suite(suite: Suite, settings: Settings, embedder: Embedder, model) -> list[Result]:
    results = []
    for s in suite.scenarios:
        ctx = fresh_context(settings, embedder, model)
        started = time.monotonic()
        try:
            outcome = s.run(ctx)
            passed, detail = s.check(ctx, outcome)
            results.append(Result(s, passed, detail, time.monotonic() - started))
        except Exception as e:
            results.append(Result(s, False, "", time.monotonic() - started, error=f"{type(e).__name__}: {e}"))
        finally:
            ctx.c.runner.close()
        r = results[-1]
        print(
            f"{'PASS' if r.passed else 'FAIL'}  {s.id:4} {s.title}  ({r.seconds:.1f}s) {r.error or r.detail}",
            flush=True,
        )
    return results
