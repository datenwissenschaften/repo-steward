import hashlib
import json
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from loguru import logger
from ops_gate.table import Table

from repo_steward.backend import Backend
from repo_steward.ops import Ops
from repo_steward.state import loaded, saved

ENABLINGS_FILE = "ops-tables.json"
CHANGED = "the changed ops table"
CHECK_EVERY = timedelta(minutes=2)
GIVE_UP_AFTER = timedelta(minutes=20)
GATE_TABLE = ("gate-table",)
ENABLING_NOTE = "🖥️ Enabling {verbs} on {hosts}: the backend signed the table of {commit}"
ENABLED_NOTE = "🖥️ Enabled {verbs} on {hosts}"
MISSED_NOTE = "🖥️ {hosts} did not install the table for {verbs} within 20 minutes; the gate keeps its old verbs"
REFUSED_NOTE = "🖥️ The backend refused to sign the ops table of {commit}, so the gates keep their old verbs: {reason}"
COMMIT_SHOWN = 7


def gate_rules(table: Table) -> dict[str, list[Any]]:
    return {
        verb: [entry, table["apps"], *(table["arguments"][name] for name in entry["arguments"])]
        for verb, entry in table["verbs"].items()
    }


# the digest shows what each changed verb runs, since a new table may pass any arguments to its programs
def shown_steps(entry: dict[str, Any]) -> str:
    return "; ".join(f"`{' '.join(step)}`" for step in entry["steps"])


def changed_verbs(before: str | None, after: str) -> str:
    old = {} if before is None else gate_rules(tomllib.loads(before))
    new = tomllib.loads(after)
    verbs = [
        f"{verb} ({shown_steps(new['verbs'][verb])})"
        for verb, rules in gate_rules(new).items()
        if verb not in old or old[verb] != rules
    ]
    return ", ".join(verbs) or CHANGED


def digest_of(table: str) -> str:
    return hashlib.sha256(table.encode()).hexdigest()


@dataclass(slots=True)
class Enabling:
    digest: str
    verbs: str
    waiting: list[str]
    enabled: list[str]
    until: str


class Enablings:
    """A merged ops table is signed by the backend, which checks its reach, and watched until every gate runs it."""

    def __init__(self, folder: Path, ops: Ops, backend: Backend, say: Callable[[str], None]) -> None:
        self.path = folder / ENABLINGS_FILE
        self.ops = ops
        self.backend = backend
        self.say = say
        self.watched = loaded(self.path, lambda document: [Enabling(**kept) for kept in document], list[Enabling]())
        self.due = datetime.now(UTC)
        # shortcut: the refused tables are kept in memory, so a restart tells a refusal once more
        self.refused: set[str] = set()

    def digests(self) -> set[str]:
        return {watched.digest for watched in self.watched}

    def enable(self, commit: str, table: str, hosts: list[str], verbs: str) -> None:
        try:
            self.backend.sign_table(commit)
        except httpx.HTTPStatusError as error:
            if not error.response.is_client_error:
                raise
            logger.error(f"The backend refused the ops table of {commit}: {error.response.text}")
            if digest_of(table) not in self.refused:
                self.refused.add(digest_of(table))
                self.say(REFUSED_NOTE.format(commit=commit[:COMMIT_SHOWN], reason=error.response.text))
            return
        until = (datetime.now(UTC) + GIVE_UP_AFTER).isoformat()
        self.watched.append(Enabling(digest_of(table), verbs, hosts, [], until))
        self.save()
        self.say(ENABLING_NOTE.format(verbs=verbs, hosts=", ".join(hosts), commit=commit[:COMMIT_SHOWN]))

    def poll(self) -> None:
        now = datetime.now(UTC)
        if now < self.due or not self.watched:
            return
        self.due = now + CHECK_EVERY
        for enabling in list(self.watched):
            self.check(enabling, now)
        self.save()

    def check(self, enabling: Enabling, now: datetime) -> None:
        for host in list(enabling.waiting):
            if enabling.digest in self.ops.call(host, GATE_TABLE)[1]:
                enabling.waiting.remove(host)
                enabling.enabled.append(host)
        if not enabling.waiting:
            self.say(ENABLED_NOTE.format(verbs=enabling.verbs, hosts=", ".join(enabling.enabled)))
        elif now > datetime.fromisoformat(enabling.until):
            self.say(MISSED_NOTE.format(verbs=enabling.verbs, hosts=", ".join(enabling.waiting)))
        else:
            return
        self.watched.remove(enabling)

    def save(self) -> None:
        saved(self.path, json.dumps([asdict(enabling) for enabling in self.watched]))
