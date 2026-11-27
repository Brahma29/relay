import threading
from typing import Protocol

import numpy as np


class Embedder(Protocol):
    def embed_passage(self, text: str) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...

    def warmup(self) -> None: ...


def normalise(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v)
    return v / n if n else v


def to_blob(vec: np.ndarray) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def from_blob(blob: bytes | None) -> np.ndarray | None:
    if not blob:
        return None
    return np.frombuffer(blob, dtype=np.float32)


class FastEmbedService:
    def __init__(self, model_name: str, cache_dir: str):
        self._model_name = model_name
        self._cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    def _get_model(self):
        if self._model is None:
            from fastembed import TextEmbedding

            self._model = TextEmbedding(self._model_name, cache_dir=self._cache_dir)
        return self._model

    def embed_passage(self, text: str) -> np.ndarray:
        with self._lock:
            return normalise(next(iter(self._get_model().passage_embed([text]))))

    def embed_query(self, text: str) -> np.ndarray:
        with self._lock:
            return normalise(next(iter(self._get_model().query_embed(text))))

    def warmup(self) -> None:
        self.embed_passage("warmup")
