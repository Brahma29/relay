import hashlib

import numpy as np
import pytest
from pydantic_ai.models.test import TestModel

from app.ai.embeddings import normalise
from app.config import Settings
from app.container import Container, build_container

WS = "T1"


class HashEmbedder:
    """Deterministic bag-of-words vectors: identical wording → identical vectors, no model download."""

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(256, dtype=np.float32)
        for word in text.lower().split():
            v[int(hashlib.md5(word.strip(".,?!").encode()).hexdigest(), 16) % 256] += 1
        return normalise(v)

    def embed_passage(self, text: str) -> np.ndarray:
        return self._vec(text)

    def embed_query(self, text: str) -> np.ndarray:
        return self._vec(text)

    def warmup(self) -> None:
        pass


def make_container(tmp_path, **overrides) -> Container:
    settings = Settings(db_path=str(tmp_path / "relay.db"), tz_name="Asia/Kolkata", **overrides)
    c = build_container(settings, embedder=HashEmbedder(), model=TestModel())
    c.people.upsert(
        WS,
        [
            {"id": "U1", "name": "brahma", "profile": {"real_name": "Brahma Swami", "display_name": "brahma"}},
            {"id": "U2", "name": "rahul", "profile": {"real_name": "Rahul Sharma", "display_name": "rahul"}},
            {"id": "UBOT", "name": "relay", "is_bot": True, "profile": {"real_name": "Relay"}},
        ],
    )
    c.messages.set_workspace_url("https://demo.slack.com")
    c.channels.enable(WS, "C1", "general", "U1")
    return c


@pytest.fixture
def container(tmp_path) -> Container:
    c = make_container(tmp_path)
    yield c
    c.runner.close()


@pytest.fixture
def post(container):
    def _post(ts: str, user: str, text: str, thread: str | None = None) -> dict | None:
        message_id = container.messages.store(
            workspace_id=WS, channel_id="C1", ts=ts, thread_ts=thread, user_id=user, text=text, source="channel"
        )
        return container.messages.get(message_id) if message_id else None

    return _post
