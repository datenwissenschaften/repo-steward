from pathlib import Path

import pytest

from repo_steward import drift
from repo_steward.drift import Drift
from repo_steward.enablings import Enablings
from tests.test_enablings import AFTER, BEFORE, COMMIT, DIGEST, Signing
from tests.test_ops import FakeSsh

OLD = "1111111111111111111111111111111111111111"


@pytest.fixture(autouse=True)
def github(monkeypatch: pytest.MonkeyPatch) -> None:
    tables = {COMMIT: AFTER, OLD: BEFORE}
    monkeypatch.setattr(drift, "head_commit", lambda token, repository: COMMIT)
    monkeypatch.setattr(drift, "path_commits", lambda token, repository, path: [COMMIT, OLD])
    monkeypatch.setattr(drift, "file_at", lambda token, repository, path, ref: tables[ref])


def checked(tmp_path: Path, ssh: FakeSsh) -> tuple[Drift, Signing]:
    backend = Signing()
    enablings = Enablings(tmp_path, ssh.ops(), backend, lambda text: None)
    found = Drift("token", ("datenwissenschaften/retro-speedlab-suite", "deploy/ops/verbs.toml"), ssh.ops(), enablings)
    found.poll()
    found.poll()
    return found, backend


def gate(digest: str) -> str:
    return f"$ /usr/bin/sha256sum /etc/ops-gate/verbs.toml\n{digest}  /etc/ops-gate/verbs.toml\n"


def test_gates_that_run_the_table_or_do_not_answer_get_nothing_signed(tmp_path: Path) -> None:
    current, enabled = checked(tmp_path, FakeSsh(0, gate(DIGEST)))
    silent, unknown = checked(tmp_path / "silent", FakeSsh(255, "ssh: connect to host main: timed out"))

    assert enabled.signed == [] and current.due is None
    assert unknown.signed == [] and silent.due is not None
