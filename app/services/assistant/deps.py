from dataclasses import dataclass

from app.core.clock import Clock
from app.repositories.memories import MemoryRepository
from app.repositories.people import PeopleRepository
from app.services.reminders import ReminderService
from app.services.retrieval import RetrievalService


@dataclass(frozen=True)
class AssistantDeps:
    workspace_id: str
    user_id: str
    clock: Clock
    people: PeopleRepository
    memories: MemoryRepository
    retrieval: RetrievalService
    reminders: ReminderService
