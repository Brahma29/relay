import logging
import os
from datetime import UTC, datetime

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app.core.health import HealthServer
from app.slack.commands import RelayCommandHandler
from app.slack.events import SlackEventHandler
from app.slack.gateway import SlackGateway
from app.slack.scheduler import ReminderScheduler
from app.slack.worker import ExtractionWorker

log = logging.getLogger(__name__)


class SlackService:
    def __init__(
        self,
        *,
        app: App,
        app_token: str,
        gateway: SlackGateway,
        worker: ExtractionWorker,
        scheduler: ReminderScheduler,
        events: SlackEventHandler,
        commands: RelayCommandHandler,
        health_port: int,
    ):
        self._app = app
        self._app_token = app_token
        self._gateway = gateway
        self._worker = worker
        self._scheduler = scheduler
        self._handler: SocketModeHandler | None = None
        self._started_at = datetime.now(UTC).isoformat(timespec="seconds")
        self._health = HealthServer(health_port, self.status)
        events.register(app)
        commands.register(app)

    def status(self) -> dict:
        client = self._handler.client if self._handler else None
        connected = bool(client and client.is_connected())
        return {
            "ok": connected,
            "slack_connected": connected,
            "bot_user_id": self._gateway.identity.user_id or None,
            "revision": self._revision(),
            "started_at": self._started_at,
        }

    @staticmethod
    def _revision() -> str | None:
        try:
            with open(os.path.join(os.path.dirname(__file__), "..", "..", "REVISION")) as f:
                return f.read().strip()
        except OSError:
            return None

    def start(self) -> None:
        self._health.start()
        auth = self._gateway.connect()
        identity = self._gateway.identity
        log.info("Connected as %s (%s) in %s", auth.get("user"), identity.user_id, auth.get("team"))
        log.info("Synced %d users", self._gateway.sync_users(identity.team_id))
        self._worker.start()
        self._scheduler.start()
        self._handler = SocketModeHandler(self._app, self._app_token)
        self._handler.start()
