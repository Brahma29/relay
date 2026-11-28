import logging
import re
from dataclasses import dataclass

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError

from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository

log = logging.getLogger(__name__)

MENTION_RE = re.compile(r"<@([UW][A-Z0-9]+)")


@dataclass
class BotIdentity:
    user_id: str = ""
    team_id: str = ""


class SlackGateway:
    def __init__(self, client: WebClient, people: PeopleRepository, messages: MessageRepository):
        self.client = client
        self.identity = BotIdentity()
        self._people = people
        self._messages = messages

    def connect(self) -> dict:
        auth = self.client.auth_test()
        self.identity.user_id, self.identity.team_id = auth["user_id"], auth["team_id"]
        self._messages.set_workspace_url(auth["url"])
        return auth

    def react(self, channel: str, ts: str, name: str) -> None:
        try:
            self.client.reactions_add(channel=channel, timestamp=ts, name=name)
        except SlackApiError as e:
            if e.response.get("error") not in ("already_reacted", "message_not_found"):
                log.warning("reaction failed: %s", e.response.get("error"))

    def unreact(self, channel: str, ts: str, name: str) -> None:
        try:
            self.client.reactions_remove(channel=channel, timestamp=ts, name=name)
        except SlackApiError:
            pass

    def post(self, workspace_id: str, channel: str, text: str, thread_ts: str | None = None) -> str:
        resp = self.client.chat_postMessage(
            channel=channel, text=text, thread_ts=thread_ts, unfurl_links=False, unfurl_media=False
        )
        self._messages.store(
            workspace_id=workspace_id,
            channel_id=channel,
            ts=resp["ts"],
            thread_ts=thread_ts,
            user_id=self.identity.user_id,
            text=text,
            source="bot",
        )
        return resp["ts"]

    def send_dm(self, workspace_id: str, user_id: str, text: str) -> tuple[str, str]:
        channel = self.client.conversations_open(users=user_id)["channel"]["id"]
        return channel, self.post(workspace_id, channel, text)

    def ensure_people(self, workspace_id: str, author: str | None, text: str | None) -> None:
        for user_id in {author, *MENTION_RE.findall(text or "")}:
            if not user_id or self._people.known(workspace_id, user_id):
                continue
            try:
                self._people.upsert(workspace_id, [self.client.users_info(user=user_id)["user"]])
            except SlackApiError as e:
                log.warning("users.info failed for %s: %s", user_id, e.response.get("error"))

    def sync_users(self, workspace_id: str) -> int:
        members, cursor = [], None
        while True:
            resp = self.client.users_list(limit=200, cursor=cursor) if cursor else self.client.users_list(limit=200)
            members += resp["members"]
            cursor = (resp.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
        return self._people.upsert(workspace_id, members)

    def strip_bot_mention(self, text: str | None) -> str:
        return re.sub(rf"<@{self.identity.user_id}>", "", text or "").strip()
