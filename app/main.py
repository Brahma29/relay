import logging

from app.config import Settings
from app.container import build_container, build_slack_service

NOISY_LOGGERS = ("slack_bolt", "httpx", "huggingface_hub")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    settings = Settings.from_env()
    if missing := settings.missing():
        raise SystemExit(f"Missing env vars: {', '.join(missing)} (see .env.example)")

    container = build_container(settings)
    logging.info("DB at %s; loading embedding model…", settings.db_path)
    container.embedder.warmup()
    build_slack_service(container).start()


if __name__ == "__main__":
    main()
