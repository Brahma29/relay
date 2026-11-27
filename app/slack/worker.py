import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from app.domain import is_trackable
from app.repositories.messages import MessageRepository
from app.services.extraction import ExtractionService
from app.slack.gateway import SlackGateway

log = logging.getLogger(__name__)

RETRY_INTERVAL_SECONDS = 120


class ExtractionWorker:
    def __init__(self, extraction: ExtractionService, messages: MessageRepository, gateway: SlackGateway):
        self._extraction = extraction
        self._messages = messages
        self._gateway = gateway
        # One worker keeps extraction in message order, so each message sees memories created by earlier ones.
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="extract")
        self._inflight: set[int] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        threading.Thread(target=self._retry_loop, daemon=True, name="extract-retry").start()

    def enqueue(self, message_id: int) -> Future | None:
        with self._lock:
            if message_id in self._inflight:
                return None
            self._inflight.add(message_id)
        return self._pool.submit(self._process, message_id)

    def _process(self, message_id: int) -> None:
        try:
            msg = self._messages.get(message_id)
            if not msg or msg.get("processed_at"):
                return
            for name in self._reactions_for(self._extraction.process_message(msg)):
                self._gateway.react(msg["channel_id"], msg["ts"], name)
        finally:
            with self._lock:
                self._inflight.discard(message_id)

    def _retry_loop(self) -> None:
        while True:
            try:
                for m in self._messages.pending():
                    self.enqueue(m["id"])
            except Exception:
                log.exception("retry sweep failed")
            time.sleep(RETRY_INTERVAL_SECONDS)

    @staticmethod
    def _reactions_for(results: list[dict]) -> set[str]:
        names = set()
        for r in results:
            if r["op"] == "created" and is_trackable(r["kind"]) and r["status"] == "open":
                names.add("white_check_mark")
            elif r["op"] == "created" and r["kind"] == "decision":
                names.add("pushpin")
            elif r["op"] == "updated":
                names.add("arrows_counterclockwise")
        return names
