"""Live LLM smoke test. Run on the Sprite:

cd ~/relay-app/current && set -a && . ~/.relay.env && set +a && .venv/bin/python scripts/smoke_llm.py
"""

import os
import sys
import tempfile
from dataclasses import replace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import Settings  # noqa: E402
from app.container import build_container  # noqa: E402
from app.slack.formatting import SlackFormatter  # noqa: E402

WS = "TSMOKE"
CONVO = [
    ("U1", "Rahul, can you finish the client proposal for Acme by Friday? We need it before the Monday meeting."),
    ("U2", "Sure, I'll have it done by Friday."),
    ("U3", "lol nice weather today"),
    ("U3", "We should use Redis for event delivery in the notifications service."),
    ("U1", "Actually let's go with Postgres LISTEN/NOTIFY instead — one less thing to run. Decided."),
    ("U3", "I'll update the architecture doc by tomorrow EOD."),
    ("U2", "I need one more day for the proposal, I'll finish it Saturday morning."),
]
QUESTIONS = [
    "What are we waiting for before Monday's meeting?",
    "What did we decide about event delivery and why? Has it changed?",
    "Mark Priya's architecture doc task as done.",
]

settings = replace(Settings.from_env(), db_path=os.path.join(tempfile.mkdtemp(), "smoke.db"))
c = build_container(settings)
c.people.upsert(
    WS,
    [
        {"id": "U1", "name": "brahma", "profile": {"real_name": "Brahma"}},
        {"id": "U2", "name": "rahul", "profile": {"real_name": "Rahul"}},
        {"id": "U3", "name": "priya", "profile": {"real_name": "Priya"}},
    ],
)
c.channels.enable(WS, "C1", "product", "U1")

for i, (user, text) in enumerate(CONVO):
    message_id = c.messages.store(
        workspace_id=WS,
        channel_id="C1",
        ts=f"{1000 + i}.000100",
        thread_ts=None,
        user_id=user,
        text=text,
        source="channel",
    )
    print(f"\n[{c.people.name_of(WS, user)}] {text}\n   → {c.extraction.process_message(c.messages.get(message_id))}")

formatter = SlackFormatter(c.clock, c.people, c.retrieval)
print("\n=== MEMORY ===")
for m in reversed(c.retrieval.recent(WS, limit=50)):
    print(formatter.memory_line(m))

for q in QUESTIONS:
    print(f"\n=== Q: {q}\n{c.assistant.answer(WS, 'U1', q)}")
