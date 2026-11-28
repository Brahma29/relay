from dataclasses import dataclass

from pydantic_ai.models import Model
from slack_bolt import App

from app.ai.embeddings import Embedder, FastEmbedService
from app.ai.models import create_chat_model
from app.config import Settings
from app.core.async_runner import AsyncRunner
from app.core.clock import Clock
from app.core.database import Database
from app.repositories.channels import ChannelRepository
from app.repositories.memories import MemoryRepository
from app.repositories.messages import MessageRepository
from app.repositories.people import PeopleRepository
from app.repositories.reminders import ReminderRepository
from app.services.assistant import AssistantService
from app.services.extraction import ExtractionService
from app.services.reminders import ReminderService
from app.services.retrieval import RetrievalService
from app.slack.commands import RelayCommandHandler
from app.slack.events import SlackEventHandler
from app.slack.formatting import SlackFormatter
from app.slack.gateway import SlackGateway
from app.slack.scheduler import ReminderScheduler
from app.slack.service import SlackService
from app.slack.worker import ExtractionWorker


@dataclass(frozen=True)
class Container:
    settings: Settings
    db: Database
    clock: Clock
    runner: AsyncRunner
    embedder: Embedder
    people: PeopleRepository
    channels: ChannelRepository
    messages: MessageRepository
    memories: MemoryRepository
    retrieval: RetrievalService
    reminders: ReminderService
    extraction: ExtractionService
    assistant: AssistantService


def build_container(settings: Settings, *, embedder: Embedder | None = None, model: Model | None = None) -> Container:
    db = Database(settings.db_path)
    clock = Clock(db, settings.tz, settings.default_due_hour)
    runner = AsyncRunner()
    embedder = embedder or FastEmbedService(settings.embed_model, settings.embed_cache)
    model = model or create_chat_model(settings)

    people = PeopleRepository(db)
    channels = ChannelRepository(db)
    messages = MessageRepository(db)
    memories = MemoryRepository(db, embedder)
    retrieval = RetrievalService(db, embedder, clock, people, messages, channels)
    reminders = ReminderService(
        settings=settings,
        clock=clock,
        reminders=ReminderRepository(db),
        memories=memories,
        people=people,
        retrieval=retrieval,
    )
    memories.subscribe(reminders.sync)

    extraction = ExtractionService(
        model=model,
        runner=runner,
        settings=settings,
        clock=clock,
        embedder=embedder,
        memories=memories,
        messages=messages,
        channels=channels,
        people=people,
        retrieval=retrieval,
    )
    assistant = AssistantService(
        model=model,
        runner=runner,
        clock=clock,
        people=people,
        memories=memories,
        messages=messages,
        retrieval=retrieval,
        reminders=reminders,
    )
    return Container(
        settings=settings,
        db=db,
        clock=clock,
        runner=runner,
        embedder=embedder,
        people=people,
        channels=channels,
        messages=messages,
        memories=memories,
        retrieval=retrieval,
        reminders=reminders,
        extraction=extraction,
        assistant=assistant,
    )


def build_slack_service(c: Container) -> SlackService:
    app = App(token=c.settings.slack_bot_token)
    gateway = SlackGateway(app.client, c.people, c.messages)
    worker = ExtractionWorker(c.extraction, c.messages, gateway)
    formatter = SlackFormatter(c.clock, c.people, c.retrieval)
    scheduler = ReminderScheduler(c.reminders, c.memories, gateway, c.settings.reminder_interval_seconds)
    events = SlackEventHandler(
        gateway=gateway,
        assistant=c.assistant,
        worker=worker,
        channels=c.channels,
        messages=c.messages,
        people=c.people,
    )
    commands = RelayCommandHandler(
        gateway=gateway,
        worker=worker,
        formatter=formatter,
        scheduler=scheduler,
        reminders=c.reminders,
        clock=c.clock,
        channels=c.channels,
        memories=c.memories,
        messages=c.messages,
        people=c.people,
        retrieval=c.retrieval,
    )
    return SlackService(
        app=app,
        app_token=c.settings.slack_app_token,
        gateway=gateway,
        worker=worker,
        scheduler=scheduler,
        events=events,
        commands=commands,
        health_port=c.settings.health_port,
    )
