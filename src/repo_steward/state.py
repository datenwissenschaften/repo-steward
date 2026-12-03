import json
import os
import re
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from repo_steward.interface.components import TEXT_DISPLAY

DISCORD_EPOCH_MILLISECONDS = 1420070400000
MILLISECONDS_PER_SECOND = 1000
SNOWFLAKE_SHIFT = 22
REQUEST_TYPES = (0, 19)
EMBED_FIELDS = ("title", "description", "url")
ALERT_TITLE = re.compile(r"([A-Z][A-Z0-9-]*-\d+) · ")
OWNER_REQUEST = "owner"
ALERT = "alert"
VERIFY = "verify"


@dataclass(slots=True, frozen=True)
class Request:
    source: str
    message: str
    thread: str
    text: str


@dataclass(slots=True)
class Thread:
    alert: bool
    text: str
    cursor: str


@dataclass(slots=True)
class PlanWork:
    paused: bool
    first: str | None
    plan: str | None
    step: str | None
    pull: str | None
    note: str | None
    failures: int
    stopped: list[str]


@dataclass(slots=True)
class State:
    after: str
    pending: list[Request]
    threads: dict[str, Thread]
    plans: PlanWork


def snowflake(moment: datetime) -> str:
    return str((int(moment.timestamp() * MILLISECONDS_PER_SECOND) - DISCORD_EPOCH_MILLISECONDS) << SNOWFLAKE_SHIFT)


def loaded[T](path: Path, read: Callable[[Any], T], empty: T) -> T:
    if not path.is_file():
        return empty
    return read(json.loads(path.read_text(encoding="utf-8")))


def saved(path: Path, text: str) -> None:
    prefix = f".{path.name}."
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=prefix, delete=False) as kept:
        kept.write(text)
        kept.flush()
        os.fsync(kept.fileno())
    try:
        os.replace(kept.name, path)
    except OSError:
        Path(kept.name).unlink()
        raise


def state_of(document: Any) -> State:
    return State(
        after=document["after"],
        pending=[Request(**request) for request in document["pending"]],
        threads={thread: Thread(**kept) for thread, kept in document["threads"].items()},
        plans=PlanWork(**document["plans"]),
    )


def load_state(path: Path) -> State:
    idle = PlanWork(paused=False, first=None, plan=None, step=None, pull=None, note=None, failures=0, stopped=[])
    return loaded(path, state_of, State(after=snowflake(datetime.now(UTC)), pending=[], threads={}, plans=idle))


def save_state(path: Path, state: State) -> None:
    saved(path, json.dumps(asdict(state)))


def asked(message: dict[str, Any], owner: str) -> bool:
    return message["type"] in REQUEST_TYPES and message["author"]["id"] == owner


def texts(components: list[dict[str, Any]]) -> list[str]:
    shown = [component["content"] for component in components if component["type"] == TEXT_DISPLAY]
    inner = [kid for component in components if "components" in component for kid in component["components"]]
    return [*shown, *(texts(inner) if inner else [])]


def posted(message: dict[str, Any]) -> str:
    embedded = [embed[field] for embed in message["embeds"] for field in EMBED_FIELDS if field in embed]
    shown = texts(message["components"]) if "components" in message else []
    return "\n".join([message["content"], *embedded, *shown]).strip()


def issue_post(message: dict[str, Any], bot: str) -> str | None:
    if message["type"] not in REQUEST_TYPES or message["author"]["id"] != bot:
        return None
    found = ALERT_TITLE.match(posted(message))
    return None if found is None else found[1]


def request_text(message: dict[str, Any]) -> str:
    if "referenced_message" not in message or message["referenced_message"] is None:
        return str(message["content"]).strip()
    return f"{message['content'].strip()}\n\nIn reply to this Discord post:\n{posted(message['referenced_message'])}"
