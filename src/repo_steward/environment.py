import json
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

import sentry_sdk
from loguru import logger
from sentry_sdk.integrations.loguru import LoguruIntegration
from sentry_sdk.scrubber import EventScrubber
from sentry_sdk.types import Event

GITHUB_TOKEN = "GITHUB_TOKEN"
BUGSINK_TOKEN = "BUGSINK_API_TOKEN"
BACKEND_KEY = "BACKEND_API_KEY"
DISCORD_TOKEN = "DISCORD_BOT_TOKEN"
DSN_VARIABLE = "BUGSINK_DSN"
EVENT_FORMAT = "{name}:{function} - {message}"
SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|DSN|JWT|DATABASE_URL", re.IGNORECASE)
SHORTEST_SECRET = 8
FILTERED = "[Filtered]"
LOG_LEVEL = "INFO"
LOGS_MODE = 0o700
WORKSPACE = Path("/workspace")
LOG_FORMAT = "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <level>{message}</level>"


def setup_logging(level: str, log_file: Path) -> None:
    # the session user runs untrusted work and must not read what the steward logs
    log_file.parent.chmod(LOGS_MODE)
    logger.remove()
    # loguru's diagnose prints a traceback's local values, which hold tokens
    logger.add(sys.stderr, format=LOG_FORMAT, level=level, diagnose=False)
    logger.add(log_file, format=LOG_FORMAT, level=level, diagnose=False)
    if DSN_VARIABLE in os.environ:
        loguru = LoguruIntegration(event_format=EVENT_FORMAT, breadcrumb_format=EVENT_FORMAT)
        secrets = secret_values(os.environ)
        sentry_sdk.init(
            dsn=os.environ[DSN_VARIABLE],
            integrations=[loguru],
            traces_sample_rate=0,
            include_local_variables=False,
            event_scrubber=EventScrubber(recursive=True),
            before_send=lambda event, hint: scrubbed(event, secrets),
        )


def secret_values(environment: Mapping[str, str]) -> list[str]:
    return [value for name, value in environment.items() if SECRET_NAME.search(name) and len(value) >= SHORTEST_SECRET]


def scrubbed(event: Event, secrets: list[str]) -> Event:
    text = json.dumps(event)
    for secret in secrets:
        text = text.replace(json.dumps(secret)[1:-1], FILTERED)
    loaded: Event = json.loads(text)
    return loaded


def redacted(text: str) -> str:
    for value in secret_values(os.environ):
        text = text.replace(value, FILTERED)
    return text


def secret(name: str) -> str:
    if name not in os.environ:
        raise RuntimeError(f"{name} is not set")
    return os.environ[name]
