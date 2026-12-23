import json
import os
import re
import secrets
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from loguru import logger

ID_BYTES = 4
OWNER_REQUEST = "owner"
ALERT = "alert"
# repo-steward 0.4 kept only the names of paused plans; their threads opened with the plan's name
OLD_STOP = re.compile(r"^⏸️ (?:The )?(?P<name>[\w-]+)(?: plan)? paused: a step failed twice")


@dataclass(slots=True, frozen=True)
class Request:
    source: str
    message: str
    thread: str
    text: str


@dataclass(slots=True, frozen=True)
class Note:
    author: str
    text: str
    at: str


@dataclass(slots=True)
class Thread:
    alert: bool
    text: str
    opened: str
    notes: list[Note]
    # the Discord thread the owner reads it in, or None when only the digest tells of it
    discord: str | None
    # the owner's mentions of its sessions, deleted with the thread
    mentions: list[str]


@dataclass(slots=True, frozen=True)
class Stop:
    name: str
    thread: str
    since: str


@dataclass(slots=True)
class PlanWork:
    paused: bool
    first: str | None
    plan: str | None
    step: str | None
    pull: str | None
    note: str | None
    failures: int
    stopped: list[Stop]


@dataclass(slots=True)
class State:
    pending: list[Request]
    threads: dict[str, Thread]
    plans: PlanWork
    # the answers to the owner's commands, deleted once they are a day old
    replies: list[str]


def new_id() -> str:
    return secrets.token_hex(ID_BYTES)


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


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


def thread_of(document: Any) -> Thread:
    notes = [Note(**note) for note in document["notes"]]
    # a thread of 0.6 lived in the console, which 0.7 replaced with Discord
    discord = document.get("discord")
    # a thread of 0.9 kept no mentions
    mentions = document.get("mentions", [])
    return Thread(document["alert"], document["text"], document["opened"], notes, discord, mentions)


# one-time migration of the 0.4 shape: its newest paused thread of the plan, paused since the load
def old_stop(name: str, threads: dict[str, Thread]) -> Stop | None:
    found = [thread for thread, kept in threads.items() if (old := OLD_STOP.match(kept.text)) and old["name"] == name]
    if not found:
        logger.info(f"The paused plan {name} has no thread any more, so it is no longer paused")
        return None
    return Stop(name, found[-1], stamp())


def plans_of(document: Any, threads: dict[str, Thread]) -> PlanWork:
    stops = [Stop(**kept) if isinstance(kept, dict) else old_stop(kept, threads) for kept in document["stopped"]]
    return PlanWork(**{**document, "stopped": [stop for stop in stops if stop is not None]})


def state_of(document: Any) -> State:
    threads = {thread: thread_of(kept) for thread, kept in document["threads"].items()}
    return State(
        pending=[Request(**request) for request in document["pending"]],
        threads=threads,
        plans=plans_of(document["plans"], threads),
        # an inbox of 0.9 kept no replies
        replies=document.get("replies", []),
    )


def load_state(path: Path) -> State:
    idle = PlanWork(paused=False, first=None, plan=None, step=None, pull=None, note=None, failures=0, stopped=[])
    return loaded(path, state_of, State(pending=[], threads={}, plans=idle, replies=[]))


def save_state(path: Path, state: State) -> None:
    saved(path, json.dumps(asdict(state)))
