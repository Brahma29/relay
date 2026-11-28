import logging
import threading
import time

from app.repositories.memories import MemoryRepository
from app.services.reminders import ReminderService
from app.slack.gateway import SlackGateway

log = logging.getLogger(__name__)


class ReminderScheduler:
    def __init__(
        self, reminders: ReminderService, memories: MemoryRepository, gateway: SlackGateway, interval_seconds: int
    ):
        self._reminders = reminders
        self._memories = memories
        self._gateway = gateway
        self._interval = interval_seconds
        self._lock = threading.Lock()

    def start(self) -> None:
        for workspace_id, memory_ids in self._memories.active_task_ids().items():
            self._reminders.backfill(workspace_id, memory_ids)
        threading.Thread(target=self._loop, daemon=True, name="reminders").start()

    def tick(self) -> list[dict]:
        with self._lock:
            outcomes = self._reminders.run_due(self._gateway)
        if outcomes:
            log.info("reminders: %s", outcomes)
        return outcomes

    def _loop(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:
                log.exception("reminder tick failed")
            time.sleep(self._interval)
