from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.database import Database

_OFFSET_KEY = "clock_offset_seconds"


class Clock:
    def __init__(self, db: Database, tz: ZoneInfo, default_due_hour: int):
        self._db = db
        self.tz = tz
        self._default_due_hour = default_due_hour

    def offset(self) -> timedelta:
        return timedelta(seconds=float(self._db.get_setting(_OFFSET_KEY, "0") or 0))

    def now(self) -> datetime:
        return datetime.now(self.tz) + self.offset()

    def advance(self, delta: timedelta) -> datetime:
        self._db.set_setting(_OFFSET_KEY, str((self.offset() + delta).total_seconds()))
        return self.now()

    def reset(self) -> None:
        self._db.set_setting(_OFFSET_KEY, "0")

    def parse(self, value: str | None) -> datetime | None:
        """Date-only values become the default due hour in the workspace timezone."""
        if not value:
            return None
        value = value.strip()
        try:
            if len(value) == 10:
                return datetime.fromisoformat(value).replace(hour=self._default_due_hour, tzinfo=self.tz)
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.tz)
        return dt.astimezone(self.tz)

    def normalize(self, value: str | None) -> str | None:
        dt = self.parse(value)
        return dt.isoformat(timespec="minutes") if dt else None

    def human(self, value: str | None) -> str:
        dt = self.parse(value)
        return dt.strftime("%a %d %b, %H:%M") if dt else "—"
