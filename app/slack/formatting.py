from app.core.clock import Clock
from app.repositories.people import PeopleRepository
from app.services.retrieval import RetrievalService

KIND_ICONS = {"decision": "📌", "task": "☑️", "commitment": "🤝", "fact": "💡", "event": "📅"}


class SlackFormatter:
    def __init__(self, clock: Clock, people: PeopleRepository, retrieval: RetrievalService):
        self._clock = clock
        self._people = people
        self._retrieval = retrieval

    def memory_line(self, m: dict) -> str:
        ws = m["workspace_id"]
        meta = [m["status"]]
        if m.get("owner_id"):
            meta.append(f"owner: {self._people.name_of(ws, m['owner_id'])}")
        if m.get("due_at"):
            meta.append(f"due: {self._clock.human(m['due_at'])}" + (" ⚠️ overdue" if m.get("overdue") else ""))
        if m.get("project"):
            meta.append(f"project: {m['project']}")
        link = self._retrieval.source_info(m).get("permalink")
        if link:
            meta.append(f"<{link}|source>")
        return f"{KIND_ICONS.get(m['kind'], '•')} *#{m['id']}* {m['content']} _({' · '.join(meta)})_"

    def memory_lines(self, rows: list[dict], empty: str) -> str:
        return "\n".join(self.memory_line(r) for r in rows) or empty
