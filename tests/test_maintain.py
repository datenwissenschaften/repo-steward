import threading
from pathlib import Path

import httpx
import pytest
from ops_gate.table import load_table

from repo_steward import approvals, maintain, ops, runs
from repo_steward.backend import Backend
from repo_steward.enablings import Enablings
from repo_steward.proposals import Proposal, Proposals
from repo_steward.repos import Repo
from repo_steward.reviews import APPROVED, Verdict
from tests.conftest import TABLE

SUITE = Repo("RetroSpeedLab/retro-speedlab-suite", Path("suite"), Path("suite.git"), "AGENTS.md", ())


def proposal(
    monkeypatch: pytest.MonkeyPatch, commit: str, approved: bool
) -> tuple[maintain.Proposed, list[tuple[str, str]]]:
    bodies: list[tuple[str, str]] = []

    def proposed(repo: Repo, token: str, branch: str, commit: str, report: str) -> str:
        bodies.append((commit, report))
        return f"https://github.com/{repo.repository}/pull/1"

    def review(repo: Repo, commit: str, report: str) -> Verdict:
        return Verdict("Codex", approved, "Looks right." if approved else "No test covers it.")

    def head(repo: Repo, *arguments: str) -> str:
        return commit + "\n"

    def changed(repo: Repo, branch: str) -> bool:
        return True

    def passing(repo: Repo, environment: dict[str, str]) -> None:
        return None

    def discard(repo: Repo, branch: str) -> None:
        return None

    def report(path: Path) -> str:
        return "Fixed the stall."

    monkeypatch.setattr(maintain, "read_as_agent", report)
    monkeypatch.setattr(maintain, "changed", changed)
    monkeypatch.setattr(maintain, "failing_check", passing)
    monkeypatch.setattr(maintain, "agent_git", head)
    monkeypatch.setattr(maintain, "discard", discard)
    monkeypatch.setattr(maintain, "proposed", proposed)
    author = maintain.Author(maintain.CLAUDE_FOOTER, review)
    return maintain.propose(SUITE, "token", "maintainer/x", Path("r.md"), "", {}, author), bodies


def test_a_commit_its_reviewer_approves_becomes_a_pull_request_that_names_the_approval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found, bodies = proposal(monkeypatch, "a" * 40, True)
    approval = f"{APPROVED.format(reviewer='Codex', commit='a' * 40)}: Looks right."

    assert found.pull_requests == ["https://github.com/RetroSpeedLab/retro-speedlab-suite/pull/1"]
    assert bodies == [("a" * 40, f"Fixed the stall.\n\n{approval}{maintain.CLAUDE_FOOTER}")]


def test_a_commit_its_reviewer_rejects_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    found, bodies = proposal(monkeypatch, "b" * 40, False)

    assert (found.pull_requests, bodies) == ([], [])
    assert found.dropped == [
        "No pull request for retro-speedlab-suite: Codex rejected `bbbbbbb`: No test covers it., "
        "so its commit was dropped."
    ]


class SigningBackend(Backend):
    def __init__(self, signed: bool) -> None:
        super().__init__("https://api.example.com", "upload-key")
        self.signed = signed

    def approval(self, proposal: str) -> str:
        if not self.signed:
            raise httpx.ConnectError("the backend restarts")
        return f"approval=1.{proposal}.signature"


def approved_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, backend: SigningBackend, ssh: list[list[str]]
) -> Proposals:
    said: list[str] = []

    def run(command: list[str]) -> tuple[int, str]:
        ssh.append(command)
        if command[-1].startswith("vacuum-journal 1G"):
            raise FileNotFoundError("ssh")
        return 0, "vacuumed"

    monkeypatch.setattr(ops, "ssh_run", run)
    proposals = Proposals(tmp_path / "proposals")
    for size, proposal in (("500M", "a1b2c3d4"), ("1G", "e5f6a7b8")):
        proposals.add(Proposal(proposal, "101", "main", ("vacuum-journal", size), "the journal is large"))
    table = load_table(TABLE)
    enablings = Enablings(tmp_path, ops.host_ops(table, said.append), lambda thread, text: None)
    for proposal in ("a1b2c3d4", "e5f6a7b8"):
        approvals.approve(proposals, enablings, backend, lambda thread: ops.host_ops(table, said.append), proposal)
    for running in [thread for thread in threading.enumerate() if thread.name.startswith(approvals.APPROVING)]:
        running.join()
    return proposals


def test_an_approved_step_runs_off_the_button_loop_and_is_deleted_only_once_it_ran(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ssh: list[list[str]] = []
    proposals = approved_on(tmp_path, monkeypatch, SigningBackend(True), ssh)

    assert [proposal.id for proposal in proposals.all()] == ["e5f6a7b8"]
    assert len(ssh) == 2


def test_an_approval_the_backend_cannot_sign_keeps_its_proposal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ssh: list[list[str]] = []
    proposals = approved_on(tmp_path, monkeypatch, SigningBackend(False), ssh)

    assert [proposal.id for proposal in proposals.all()] == ["a1b2c3d4", "e5f6a7b8"]
    assert ssh == []


def test_a_pushed_branch_whose_pull_request_did_not_open_is_reported_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pushed: list[str] = []

    def unopened(token: str, repository: str, branch: str, title: str, body: str) -> str:
        raise httpx.ConnectError("GitHub is away")

    def collect(repo: Repo, branch: str) -> None:
        return None

    def push(repo: Repo, token: str, branch: str, commit: str) -> None:
        pushed.append(branch)

    def title(repo: Repo, branch: str) -> str:
        return "Fix the stall"

    monkeypatch.setattr(maintain, "collect", collect)
    monkeypatch.setattr(maintain, "push", push)
    monkeypatch.setattr(maintain, "title", title)
    monkeypatch.setattr(maintain, "open_pull_request", unopened)

    assert maintain.proposed(SUITE, "token", "maintainer/x", "c" * 40, "Fixed.") is None
    assert pushed == ["maintainer/x"]


def test_a_run_the_backend_cannot_record_is_only_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(url: str, **options: object) -> httpx.Response:
        raise httpx.ConnectError("the backend restarts")

    monkeypatch.setattr("repo_steward.runs.httpx.put", down)

    runs.publish_run("https://api.example.com", "key", "2026-12-02T0100", 1, 0)
