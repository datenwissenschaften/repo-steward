from pathlib import Path

import pytest

from repo_steward import drift
from repo_steward.drift import DRIFT_NOTE, Drift, digest_of
from repo_steward.enablings import Enablings
from repo_steward.proposals import Proposals
from tests.test_enablings import AFTER, BEFORE, COMMIT, DIGEST, UPTIME_STEPS
from tests.test_inbox import ANSWER, FakeDiscord, inbox, said
from tests.test_ops import FakeSsh

OLD = "1111111111111111111111111111111111111111"


class FakeGithub:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tables = {COMMIT: AFTER, OLD: BEFORE}
        monkeypatch.setattr(drift, "head_commit", self.head_commit)
        monkeypatch.setattr(drift, "path_commits", self.path_commits)
        monkeypatch.setattr(drift, "file_at", self.file_at)

    def head_commit(self, token: str, repository: str) -> str:
        return COMMIT

    def path_commits(self, token: str, repository: str, path: str) -> list[str]:
        return [COMMIT, OLD]

    def file_at(self, token: str, repository: str, path: str, ref: str) -> str | None:
        return self.tables[ref]


def checked(tmp_path: Path, ssh: FakeSsh) -> tuple[Drift, Proposals]:
    proposals = Proposals(tmp_path / "proposals")
    enablings = Enablings(tmp_path, ssh.ops(), lambda thread, text: None)
    found = Drift(
        "token",
        ("datenwissenschaften/retro-speedlab-suite", "deploy/ops/verbs.toml"),
        ssh.ops(),
        proposals,
        enablings,
        inbox(tmp_path),
    )
    found.poll()
    found.poll()
    return found, proposals


def gate(digest: str) -> str:
    return f"$ /usr/bin/sha256sum /etc/ops-gate/verbs.toml\n{digest}  /etc/ops-gate/verbs.toml\n"


def test_a_table_on_main_the_gates_do_not_run_gets_one_enable_card_naming_its_new_verbs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    FakeGithub(monkeypatch)
    _, proposals = checked(tmp_path, FakeSsh(0, gate(digest_of(BEFORE))))

    [proposal] = proposals.all()
    assert (proposal.thread, proposal.host, proposal.reason) == (ANSWER, "main, home-lab", UPTIME_STEPS)
    assert proposal.words == ("enable", COMMIT[:16], DIGEST)
    assert said(ANSWER, DRIFT_NOTE.format(commit=COMMIT[:7], hosts="main, home-lab", verbs=UPTIME_STEPS))[2] in [
        call[2] for call in fake.written()
    ]
    _, again = checked(tmp_path, FakeSsh(0, gate(digest_of(BEFORE))))
    assert len(again.all()) == 1


def test_gates_that_run_the_table_or_do_not_answer_get_no_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeDiscord(monkeypatch, [])
    FakeGithub(monkeypatch)
    current, enabled = checked(tmp_path, FakeSsh(0, gate(DIGEST)))
    silent, unknown = checked(tmp_path / "silent", FakeSsh(255, "ssh: connect to host main: timed out"))

    assert enabled.all() == [] and current.due is None
    assert unknown.all() == [] and silent.due is not None
