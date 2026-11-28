import logging

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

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
    ):
        self._app = app
        self._app_token = app_token
        self._gateway = gateway
        self._worker = worker
        self._scheduler = scheduler
        events.register(app)
        commands.register(app)

    def start(self) -> None:
        auth = self._gateway.connect()
        identity = self._gateway.identity
        log.info("Connected as %s (%s) in %s", auth.get("user"), identity.user_id, auth.get("team"))
        log.info("Synced %d users", self._gateway.sync_users(identity.team_id))
        self._worker.start()
        self._scheduler.start()
        SocketModeHandler(self._app, self._app_token).start()
