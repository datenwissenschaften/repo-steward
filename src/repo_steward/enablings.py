import hashlib
import json
import tomllib
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from ops_gate.table import Table

from repo_steward.ops import Ops
from repo_steward.proposals import ENABLE, Proposal, new_id
from repo_steward.state import loaded, saved

ENABLINGS_FILE = "enablings.json"
COMMIT_SHOWN = 16
CHANGED = "the changed ops table"
NEEDS_ENABLE = "🖥️ The merge changes the ops verbs {verbs}; the owner enables them on {hosts} with Approve on this card"
CHECK_EVERY = timedelta(minutes=2)
GIVE_UP_AFTER = timedelta(minutes=20)
GATE_TABLE = ("gate-table",)
ENABLING_NOTE = "🖥️ Enabling {verbs} on {hosts}: each server installs the signed table within a few minutes"
ENABLED_NOTE = "🖥️ Enabled {verbs} on {hosts}"
MISSED_NOTE = "🖥️ {hosts} did not install the table for {verbs} within 20 minutes; the gate keeps its old verbs"


def gate_rules(table: Table) -> dict[str, list[Any]]:
    return {
        verb: [entry, table["apps"], *(table["arguments"][name] for name in entry["arguments"])]
        for verb, entry in table["verbs"].items()
    }


# the card shows what each changed verb runs, since a new table may pass any arguments to docker or dokku
def shown_steps(entry: dict[str, Any]) -> str:
    return "; ".join(f"`{' '.join(step)}`" for step in entry["steps"])


def enabling(thread: str, commit: str, before: str | None, after: str | None) -> Proposal | None:
    if after is None or before == after:
        return None
    old = {} if before is None else gate_rules(tomllib.loads(before))
    new = tomllib.loads(after)
    verbs = [
        f"{verb} ({shown_steps(new['verbs'][verb])})"
        for verb, rules in gate_rules(new).items()
        if verb not in old or old[verb] != rules
    ]
    digest = hashlib.sha256(after.encode()).hexdigest()
    hosts = ", ".join(new["hosts"])
    return Proposal(new_id(), thread, hosts, (ENABLE, commit[:COMMIT_SHOWN], digest), ", ".join(verbs) or CHANGED)


@dataclass(slots=True)
class Enabling:
    thread: str
    digest: str
    verbs: str
    waiting: list[str]
    enabled: list[str]
    until: str


class Enablings:
    def __init__(self, folder: Path, ops: Ops, note: Callable[[str, str], None]) -> None:
        self.path = folder / ENABLINGS_FILE
        self.ops = ops
        self.note = note
        self.watched = loaded(self.path, lambda document: [Enabling(**kept) for kept in document], list[Enabling]())
        self.due = datetime.now(UTC)

    def watch(self, proposal: Proposal) -> None:
        hosts = proposal.host.split(", ")
        until = (datetime.now(UTC) + GIVE_UP_AFTER).isoformat()
        self.watched.append(Enabling(proposal.thread, proposal.words[2], proposal.reason, hosts, [], until))
        self.save()
        self.note(proposal.thread, ENABLING_NOTE.format(verbs=proposal.reason, hosts=proposal.host))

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
            self.note(enabling.thread, ENABLED_NOTE.format(verbs=enabling.verbs, hosts=", ".join(enabling.enabled)))
        elif now > datetime.fromisoformat(enabling.until):
            self.note(enabling.thread, MISSED_NOTE.format(verbs=enabling.verbs, hosts=", ".join(enabling.waiting)))
        else:
            return
        self.watched.remove(enabling)

    def save(self) -> None:
        saved(self.path, json.dumps([asdict(enabling) for enabling in self.watched]))
