import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


def _expand(path: str) -> str:
    return os.path.expanduser(path)


@dataclass(frozen=True)
class Settings:
    slack_bot_token: str | None = None
    slack_app_token: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str = "unused"
    llm_model: str | None = None
    # OpenRouter reserves credit for max_tokens up front; uncapped requests fail with 402 on small balances.
    llm_max_tokens: int = 2000
    tz_name: str = "UTC"
    db_path: str = field(default_factory=lambda: _expand("~/relay-data/relay.db"))
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_cache: str = field(default_factory=lambda: _expand("~/.cache/fastembed"))
    task_confidence_threshold: float = 0.75
    dedupe_similarity: float = 0.93
    default_due_hour: int = 17
    reminder_policy: str = "-24h,0h,+24h"
    escalate_after_hours: int = 48
    quiet_hours: str = ""
    reminder_interval_seconds: int = 30
    health_port: int = 8080

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.environ.get
        return cls(
            slack_bot_token=env("SLACK_BOT_TOKEN"),
            slack_app_token=env("SLACK_APP_TOKEN"),
            llm_base_url=env("LLM_BASE_URL"),
            llm_api_key=env("LLM_API_KEY", "unused"),
            llm_model=env("LLM_MODEL"),
            llm_max_tokens=int(env("LLM_MAX_TOKENS", "2000")),
            tz_name=env("RELAY_TZ", "UTC"),
            db_path=_expand(env("RELAY_DB", "~/relay-data/relay.db")),
            embed_model=env("RELAY_EMBED_MODEL", "BAAI/bge-small-en-v1.5"),
            embed_cache=_expand(env("FASTEMBED_CACHE_PATH", "~/.cache/fastembed")),
            task_confidence_threshold=float(env("RELAY_TASK_CONFIDENCE", "0.75")),
            dedupe_similarity=float(env("RELAY_DEDUPE_SIMILARITY", "0.93")),
            default_due_hour=int(env("RELAY_DEFAULT_DUE_HOUR", "17")),
            reminder_policy=env("RELAY_REMINDER_POLICY", "-24h,0h,+24h"),
            escalate_after_hours=int(env("RELAY_ESCALATE_AFTER_HOURS", "48")),
            quiet_hours=env("RELAY_QUIET_HOURS", ""),
            reminder_interval_seconds=int(env("RELAY_REMINDER_INTERVAL", "30")),
            health_port=int(env("RELAY_HEALTH_PORT", "8080")),
        )

    def missing(self) -> list[str]:
        required = {
            "SLACK_BOT_TOKEN": self.slack_bot_token,
            "SLACK_APP_TOKEN": self.slack_app_token,
            "LLM_BASE_URL": self.llm_base_url,
            "LLM_MODEL": self.llm_model,
        }
        return [key for key, value in required.items() if not value]

    def problems(self) -> list[str]:
        issues = [f"{key} is not set" for key in self.missing()]
        prefixes = {
            "SLACK_BOT_TOKEN": (self.slack_bot_token, "xoxb-"),
            "SLACK_APP_TOKEN": (self.slack_app_token, "xapp-"),
        }
        for key, (value, prefix) in prefixes.items():
            if value and not value.startswith(prefix):
                issues.append(f"{key} should start with {prefix} (are the two Slack tokens swapped?)")
        return issues
