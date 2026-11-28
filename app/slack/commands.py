import logging
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta

from slack_bolt import App
from slack_sdk.errors import SlackApiError

from app.core.clock import Clock
from app.repositories.channels import ChannelRepository
from app.repositories.memories import MemoryRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository
from app.services.reminders import ReminderService
from app.services.retrieval import RetrievalService
from app.slack.events import ALLOWED_SUBTYPES
from app.slack.formatting import SlackFormatter
from app.slack.gateway import SlackGateway
from app.slack.help import HELP
from app.slack.scheduler import ReminderScheduler
from app.slack.worker import ExtractionWorker

log = logging.getLogger(__name__)

IMPORT_DEFAULT, IMPORT_MAX = 50, 200
CLOCK_UNITS = {"d": "days", "h": "hours", "m": "minutes"}


@dataclass(frozen=True)
class CommandContext:
    workspace_id: str
    channel_id: str
    user_id: str
    arg: str
    respond: Callable


class RelayCommandHandler:
    def __init__(
        self,
        *,
        gateway: SlackGateway,
        worker: ExtractionWorker,
        formatter: SlackFormatter,
        scheduler: ReminderScheduler,
        reminders: ReminderService,
        clock: Clock,
        channels: ChannelRepository,
        memories: MemoryRepository,
        messages: MessageRepository,
        people: PeopleRepository,
        retrieval: RetrievalService,
    ):
        self._gateway = gateway
        self._worker = worker
        self._fmt = formatter
        self._scheduler = scheduler
        self._reminders = reminders
        self._clock = clock
        self._channels = channels
        self._memories = memories
        self._messages = messages
        self._people = people
        self._retrieval = retrieval
        self._subcommands: dict[str, Callable[[CommandContext], None]] = {
            "enable": self.enable,
            "disable": self.disable,
            "import": self.import_history,
            "tasks": self.tasks,
            "decisions": self.decisions,
            "reminders": self.reminders,
            "memory": self.memory,
            "show": self.show,
            "forget": self.forget,
            "clear": self.forget,
            "clock": self.clock,
            "sync": self.sync,
        }

    def register(self, app: App) -> None:
        app.command("/relay")(self.on_command)

    def on_command(self, ack, respond, command) -> None:
        ack()
        parts = (command.get("text") or "").strip().split(maxsplit=1)
        name = parts[0].lower() if parts else "help"
        handler = self._subcommands.get(name)
        if not handler:
            respond(HELP)
            return
        ctx = CommandContext(
            workspace_id=command["team_id"],
            channel_id=command["channel_id"],
            user_id=command["user_id"],
            arg=parts[1].strip() if len(parts) > 1 else "",
            respond=respond,
        )
        try:
            handler(ctx)
        except Exception as e:
            log.exception("/relay %s failed", name)
            respond(f"Something went wrong: `{e}`")

    def enable(self, c: CommandContext) -> None:
        try:
            info = self._gateway.client.conversations_info(channel=c.channel_id)["channel"]
        except SlackApiError:
            c.respond("I can't see this channel. Invite me first: `/invite @Relay`")
            return
        if info.get("is_im") or info.get("is_mpim"):
            c.respond("Enable works in channels. In DMs just ask me things directly.")
        elif info.get("is_private"):
            c.respond("Private channels aren't supported yet.")
        elif not info.get("is_member"):
            c.respond("Invite me first: `/invite @Relay`, then run `/relay enable` again.")
        else:
            self._channels.enable(c.workspace_id, c.channel_id, info.get("name"), c.user_id)
            c.respond(
                response_type="in_channel",
                text=f"🧠 <@{c.user_id}> enabled Relay in this channel. I'll quietly remember decisions, "
                "knowledge and commitments (✅ = task tracked, 📌 = decision recorded). "
                "`/relay import` to learn from recent history · `/relay disable` to stop.",
            )

    def disable(self, c: CommandContext) -> None:
        self._channels.disable(c.workspace_id, c.channel_id, c.user_id)
        c.respond(response_type="in_channel", text=f"<@{c.user_id}> disabled Relay here. I won't read new messages.")

    def import_history(self, c: CommandContext) -> None:
        if not self._channels.is_enabled(c.workspace_id, c.channel_id):
            c.respond("Run `/relay enable` first.")
            return
        limit = max(1, min(int(c.arg) if c.arg.isdigit() else IMPORT_DEFAULT, IMPORT_MAX))
        history = self._gateway.client.conversations_history(channel=c.channel_id, limit=limit)["messages"]
        new_ids = []
        for m in reversed(history):
            if m.get("subtype") not in ALLOWED_SUBTYPES or m.get("bot_id") or not m.get("user"):
                continue
            self._gateway.ensure_people(c.workspace_id, m["user"], m.get("text"))
            message_id = self._messages.store(
                workspace_id=c.workspace_id,
                channel_id=c.channel_id,
                ts=m["ts"],
                thread_ts=m.get("thread_ts"),
                user_id=m["user"],
                text=m.get("text") or "",
                source="channel",
            )
            if message_id:
                new_ids.append(message_id)
        c.respond(f"Importing {len(new_ids)} new messages (of {len(history)} fetched)… I'll report back when done.")
        futures = [f for f in (self._worker.enqueue(i) for i in new_ids) if f]

        def report() -> None:
            for f in futures:
                f.result()
            c.respond(
                f"✅ Import finished: processed {len(new_ids)} messages. Try `/relay memory` or `/relay tasks all`."
            )

        threading.Thread(target=report, daemon=True).start()

    def tasks(self, c: CommandContext) -> None:
        ws, arg = c.workspace_id, c.arg.lower()
        if arg in ("", "mine", "me"):
            title, rows = "Your pending tasks", self._retrieval.list_tasks(ws, owner_id=c.user_id)
        elif arg == "overdue":
            title, rows = "Overdue tasks", self._retrieval.list_tasks(ws, overdue_only=True)
        elif arg == "all":
            title, rows = "All pending tasks", self._retrieval.list_tasks(ws)
        else:
            user_id, _ = self._people.resolve(ws, c.arg, c.user_id)
            if not user_id:
                c.respond(f"Couldn't find a single person matching `{c.arg}`.")
                return
            title = f"Pending tasks for {self._people.name_of(ws, user_id)}"
            rows = self._retrieval.list_tasks(ws, owner_id=user_id)
        c.respond(f"*{title}*\n" + self._fmt.memory_lines(rows, "_Nothing pending._"))

    def reminders(self, c: CommandContext) -> None:
        mine = c.arg.lower() not in ("all", "everyone")
        recipient = c.user_id if mine else None
        upcoming = self._reminders.upcoming(c.workspace_id, recipient)
        sent = self._reminders.recently_sent(c.workspace_id, recipient)

        def line(r: dict) -> str:
            note = f" · “{r['note']}”" if r.get("note") else ""
            return f"• #{r['memory_id']} · {r['kind']} → {r['to']} · {r['when']}{note}"

        c.respond(
            f"*{'Your reminders' if mine else 'All reminders'}*\n*Upcoming*\n"
            + ("\n".join(map(line, upcoming)) or "_None scheduled._")
            + "\n*Sent in the last 72h*\n"
            + ("\n".join(map(line, sent)) or "_None._")
        )

    def decisions(self, c: CommandContext) -> None:
        rows = self._retrieval.recent(c.workspace_id, kinds=["decision"], limit=15)
        c.respond("*Latest decisions*\n" + self._fmt.memory_lines(rows, "_None yet._"))

    def memory(self, c: CommandContext) -> None:
        if c.arg:
            rows = self._retrieval.search(c.workspace_id, c.arg, limit=10)
            c.respond(f"*Memory matching* _{c.arg}_\n" + self._fmt.memory_lines(rows, "_Nothing found._"))
        else:
            rows = self._retrieval.recent(c.workspace_id, limit=15)
            c.respond("*Latest memories*\n" + self._fmt.memory_lines(rows, "_Nothing yet._"))

    def show(self, c: CommandContext) -> None:
        ws, memory_id = c.workspace_id, c.arg.lstrip("#")
        memory = self._memories.get(int(memory_id), ws) if memory_id.isdigit() else None
        if not memory:
            c.respond("Usage: `/relay show <id>` (id not found)")
            return
        lines = [self._fmt.memory_line(memory)]
        source = self._retrieval.source_info(memory)
        if source.get("quote"):
            lines.append(f"> {source['quote']}\n— {source['said_by']} in {source['channel']}")
        chain = self._memories.history(memory["id"], ws)
        if len(chain) > 1:
            lines.append(
                "*History:*\n"
                + "\n".join(
                    f"{'→ ' if i else ''}#{h['id']} ({h['status']}, {h['created_at'][:10]}): {h['content']}"
                    for i, h in enumerate(chain)
                )
            )
        reminder_history = self._reminders.history(memory["id"])
        if reminder_history:
            lines.append(
                "*Reminders:*\n"
                + "\n".join(f"• {r['kind']} → {r['to']} · {r['status']} · {r['when']}" for r in reminder_history)
            )
        changes = self._memories.changes_log(memory["id"])
        if changes:
            lines.append(
                "*Changes:*\n"
                + "\n".join(
                    f"• {ch['at'][:16]} {ch['action']} by {self._actor_name(ws, ch['actor'])}"
                    + (f": {ch['after']}" if ch["action"] == "updated" else "")
                    for ch in changes[-8:]
                )
            )
        c.respond("\n".join(lines))

    def forget(self, c: CommandContext) -> None:
        memory_id = c.arg.lstrip("#")
        if not memory_id.isdigit():
            rows = self._retrieval.search(c.workspace_id, c.arg, limit=5) if c.arg else []
            candidates = f" Candidates:\n{self._fmt.memory_lines(rows, '')}" if rows else ""
            c.respond("Usage: `/relay forget <id>`." + candidates)
            return
        deleted = self._memories.soft_delete(int(memory_id), c.workspace_id, actor=c.user_id)
        c.respond(f"🗑️ Forgot #{memory_id}." if deleted else f"#{memory_id} not found.")

    def clock(self, c: CommandContext) -> None:
        relative = re.fullmatch(r"\+?(\d+)([dhm])", c.arg)
        absolute = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T](\d{1,2}:\d{2})", c.arg)
        if c.arg == "reset":
            self._clock.reset()
        elif relative:
            self._clock.advance(timedelta(**{CLOCK_UNITS[relative.group(2)]: int(relative.group(1))}))
        elif absolute:
            hour, minute = absolute.group(2).split(":")
            target = self._clock.parse(f"{absolute.group(1)}T{int(hour):02d}:{minute}")
            self._clock.advance(target - self._clock.now())
        elif c.arg:
            c.respond("Usage: `/relay clock +1d | +3h | +30m | 2026-12-03 18:00 | reset`")
            return
        c.respond(f"🕒 Relay time is now *{self._clock.now():%A %d %b %Y, %H:%M}* ({self._clock.tz.key})")
        threading.Thread(target=self._scheduler.tick, daemon=True).start()

    def sync(self, c: CommandContext) -> None:
        c.respond(f"Synced {self._gateway.sync_users(c.workspace_id)} users.")

    def _actor_name(self, ws: str, actor: str | None) -> str:
        return self._people.name_of(ws, actor) if actor and actor.startswith("U") else (actor or "?")
