import logging

from slack_bolt import App

from app.repositories.channels import ChannelRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository
from app.services.assistant import AssistantService
from app.slack.gateway import SlackGateway
from app.slack.help import HELP
from app.slack.worker import ExtractionWorker

log = logging.getLogger(__name__)

ALLOWED_SUBTYPES = (None, "thread_broadcast", "file_share")
AGENT_ERROR = "Sorry, something went wrong while I was looking that up. Please try again."
ENABLE_TIP = "\n\n_Tip: I'm not remembering this channel yet. Run `/relay enable` to turn that on._"


class SlackEventHandler:
    def __init__(
        self,
        *,
        gateway: SlackGateway,
        assistant: AssistantService,
        worker: ExtractionWorker,
        channels: ChannelRepository,
        messages: MessageRepository,
        people: PeopleRepository,
    ):
        self._gateway = gateway
        self._assistant = assistant
        self._worker = worker
        self._channels = channels
        self._messages = messages
        self._people = people

    def register(self, app: App) -> None:
        app.event("message")(self.on_message)
        app.event("app_mention")(self.on_mention)
        app.event("team_join")(self.on_user_changed)
        app.event("user_change")(self.on_user_changed)

    def on_message(self, event: dict, context) -> None:
        if event.get("subtype") not in ALLOWED_SUBTYPES or event.get("bot_id"):
            return
        user_id = event.get("user")
        if not user_id or user_id == self._gateway.identity.user_id:
            return
        ws = self._workspace(context)
        self._gateway.ensure_people(ws, user_id, event.get("text"))
        if event.get("channel_type") == "im":
            self._on_dm(ws, event)
        elif event.get("channel_type") in ("channel", "group") and self._channels.is_enabled(ws, event["channel"]):
            message_id = self._messages.store(
                workspace_id=ws,
                channel_id=event["channel"],
                ts=event["ts"],
                thread_ts=event.get("thread_ts"),
                user_id=user_id,
                text=event.get("text") or "",
                source="channel",
            )
            if message_id:
                self._worker.enqueue(message_id)

    def on_mention(self, event: dict, context) -> None:
        user_id = event.get("user")
        if not user_id:
            return
        ws = self._workspace(context)
        channel, ts, thread_ts = event["channel"], event["ts"], event.get("thread_ts")
        self._gateway.ensure_people(ws, user_id, event.get("text"))
        text = self._gateway.strip_bot_mention(event.get("text"))
        if not text:
            self._gateway.post(ws, channel, HELP, thread_ts=thread_ts or ts)
            return
        reply = self._answer(ws, channel, ts, user_id, text, with_history=bool(thread_ts), thread_ts=thread_ts)
        if reply != AGENT_ERROR and not self._channels.is_enabled(ws, channel):
            reply += ENABLE_TIP
        self._gateway.post(ws, channel, reply, thread_ts=thread_ts or ts)

    def on_user_changed(self, event: dict, context) -> None:
        self._people.upsert(self._workspace(context), [event["user"]])

    def _on_dm(self, ws: str, event: dict) -> None:
        channel, ts, thread_ts = event["channel"], event["ts"], event.get("thread_ts")
        message_id = self._messages.store(
            workspace_id=ws,
            channel_id=channel,
            ts=ts,
            thread_ts=thread_ts,
            user_id=event["user"],
            text=event.get("text") or "",
            source="dm",
        )
        if not message_id:
            return
        reply = self._answer(
            ws, channel, ts, event["user"], event.get("text") or "", with_history=True, thread_ts=thread_ts
        )
        self._gateway.post(ws, channel, reply, thread_ts=thread_ts)

    def _answer(
        self, ws: str, channel: str, ts: str, user_id: str, text: str, *, with_history: bool, thread_ts: str | None
    ) -> str:
        self._gateway.react(channel, ts, "eyes")
        try:
            history = (
                self._assistant.conversation_history(ws, channel, thread_ts, ts, self._gateway.identity.user_id)
                if with_history
                else []
            )
            return self._assistant.answer(ws, user_id, text, history)
        except Exception:
            log.exception("assistant failed")
            return AGENT_ERROR
        finally:
            self._gateway.unreact(channel, ts, "eyes")

    def _workspace(self, context) -> str:
        return context.team_id or self._gateway.identity.team_id
