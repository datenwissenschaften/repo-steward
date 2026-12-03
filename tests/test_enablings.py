import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ops_gate.table import load_table

from repo_steward.enablings import CHANGED, ENABLED_NOTE, ENABLING_NOTE, MISSED_NOTE, Enablings, enabling
from repo_steward.ops import Ops
from tests.conftest import TABLE
from tests.test_ops import FakeSsh

UPTIME_STEPS = "uptime (`/usr/bin/uptime`)"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BEFORE = TABLE.read_text(encoding="utf-8")
UPTIME = '[verbs.uptime]\nclass = "read"\nlimit = "reads"\nabout = "Uptime."\narguments = []\n'
AFTER = f'{BEFORE}\n{UPTIME}steps = [["/usr/bin/uptime"]]\n'
DIGEST = hashlib.sha256(AFTER.encode()).hexdigest()


def test_a_merged_table_change_proposes_enabling_its_new_or_changed_verbs() -> None:
    proposal = enabling("101", COMMIT, BEFORE, AFTER)

    assert enabling("101", COMMIT, BEFORE, BEFORE) is None
    assert enabling("101", COMMIT, None, None) is None
    assert proposal is not None
    assert (proposal.thread, proposal.host, proposal.reason) == ("101", "main, home-lab", UPTIME_STEPS)
    assert proposal.words == ("enable", COMMIT[:16], DIGEST)
    limits = BEFORE.replace("calls = 60", "calls = 30")
    changed, first = enabling("101", COMMIT, BEFORE, limits), enabling("101", COMMIT, None, BEFORE)
    assert changed is not None and changed.reason == CHANGED
    assert first is not None and "docker-usage (`/usr/bin/docker system df`)" in first.reason


class Notes:
    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []

    def __call__(self, thread: str, text: str) -> None:
        self.said.append((thread, text))


def watching(tmp_path: Path, ssh: FakeSsh) -> tuple[Notes, Enablings]:
    notes = Notes()
    enablings = Enablings(tmp_path, Ops(load_table(TABLE), ssh, ssh.said.append), notes)
    proposal = enabling("101", COMMIT, BEFORE, AFTER)
    assert proposal is not None
    enablings.watch(proposal)
    return notes, enablings


def test_an_approved_table_is_confirmed_once_every_gate_runs_it(tmp_path: Path) -> None:
    ssh = FakeSsh(0, f"$ /usr/bin/sha256sum /etc/ops-gate/verbs.toml\n{DIGEST}  /etc/ops-gate/verbs.toml\n")
    notes, enablings = watching(tmp_path, ssh)
    enablings.poll()
    enablings.poll()

    assert notes.said == [
        ("101", ENABLING_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab")),
        ("101", ENABLED_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab")),
    ]
    assert [command[-2:] for command in ssh.commands] == [["main", "gate-table"], ["home-lab", "gate-table"]]
    assert Enablings(tmp_path, enablings.ops, notes).watched == []


def test_a_gate_that_keeps_its_old_table_is_reported_after_twenty_minutes(tmp_path: Path) -> None:
    notes, enablings = watching(tmp_path, FakeSsh(0, "0" * 64))
    enablings.poll()
    assert len(notes.said) == 1
    enablings.watched[0].until = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    enablings.due = datetime.now(UTC)
    enablings.poll()

    assert notes.said[-1] == ("101", MISSED_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab"))
    assert enablings.watched == []
