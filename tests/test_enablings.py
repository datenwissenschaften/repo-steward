import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ops_gate.table import load_table

from repo_steward.backend import Backend
from repo_steward.enablings import CHANGED, ENABLED_NOTE, ENABLING_NOTE, MISSED_NOTE, Enablings, changed_verbs
from repo_steward.ops import Ops
from tests.conftest import TABLE
from tests.test_ops import FakeSsh

UPTIME_STEPS = "uptime (`/usr/bin/uptime`)"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BEFORE = TABLE.read_text(encoding="utf-8")
UPTIME = '[verbs.uptime]\nclass = "read"\nlimit = "reads"\nabout = "Uptime."\narguments = []\n'
AFTER = f'{BEFORE}\n{UPTIME}steps = [["/usr/bin/uptime"]]\n'
DIGEST = hashlib.sha256(AFTER.encode()).hexdigest()


def test_a_changed_table_names_its_new_or_changed_verbs_with_what_they_run() -> None:
    assert changed_verbs(BEFORE, AFTER) == UPTIME_STEPS
    assert changed_verbs(BEFORE, BEFORE.replace("calls = 60", "calls = 30")) == CHANGED
    assert "docker-usage (`/usr/bin/docker system df`)" in changed_verbs(None, BEFORE)


class Signing(Backend):
    def __init__(self) -> None:
        super().__init__("https://api.example.com", "upload-key")
        self.signed: list[str] = []

    def sign_table(self, commit: str) -> None:
        self.signed.append(commit)


def watching(tmp_path: Path, ssh: FakeSsh) -> tuple[list[str], Enablings]:
    said: list[str] = []
    enablings = Enablings(tmp_path, Ops(load_table(TABLE), ssh, ssh.said.append), Signing(), said.append)
    enablings.enable(COMMIT, AFTER, ["main", "home-lab"], UPTIME_STEPS)
    return said, enablings


def test_a_signed_table_is_confirmed_once_every_gate_runs_it(tmp_path: Path) -> None:
    ssh = FakeSsh(0, f"$ /usr/bin/sha256sum /etc/ops-gate/verbs.toml\n{DIGEST}  /etc/ops-gate/verbs.toml\n")
    said, enablings = watching(tmp_path, ssh)
    enablings.poll()
    enablings.poll()

    assert said == [
        ENABLING_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab", commit=COMMIT[:7]),
        ENABLED_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab"),
    ]
    assert [command[-2:] for command in ssh.commands] == [["main", "gate-table"], ["home-lab", "gate-table"]]
    assert Enablings(tmp_path, enablings.ops, Signing(), said.append).watched == []


def test_a_gate_that_keeps_its_old_table_is_reported_after_twenty_minutes(tmp_path: Path) -> None:
    said, enablings = watching(tmp_path, FakeSsh(0, "0" * 64))
    enablings.poll()
    assert len(said) == 1
    enablings.watched[0].until = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    enablings.due = datetime.now(UTC)
    enablings.poll()

    assert said[-1] == MISSED_NOTE.format(verbs=UPTIME_STEPS, hosts="main, home-lab")
    assert enablings.watched == []
