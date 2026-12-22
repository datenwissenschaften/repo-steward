from pathlib import Path

import httpx
import pytest

from repo_steward import maintain, runs
from repo_steward.repos import Repo

SUITE = Repo("RetroSpeedLab/retro-speedlab-suite", Path("suite"), Path("suite.git"), "AGENTS.md", ())


def proposal(
    monkeypatch: pytest.MonkeyPatch, commit: str, check: str | None
) -> tuple[maintain.Proposed, list[tuple[str, str]]]:
    bodies: list[tuple[str, str]] = []

    def proposed(repo: Repo, token: str, branch: str, commit: str, report: str) -> str:
        bodies.append((commit, report))
        return f"https://github.com/{repo.repository}/pull/1"

    def head(repo: Repo, *arguments: str) -> str:
        return commit + "\n"

    def changed(repo: Repo, branch: str) -> bool:
        return True

    def checked(repo: Repo, environment: dict[str, str]) -> str | None:
        return check

    def discard(repo: Repo, branch: str) -> None:
        return None

    def report(path: Path) -> str:
        return "Fixed the stall."

    monkeypatch.setattr(maintain, "read_as_agent", report)
    monkeypatch.setattr(maintain, "changed", changed)
    monkeypatch.setattr(maintain, "failing_check", checked)
    monkeypatch.setattr(maintain, "agent_git", head)
    monkeypatch.setattr(maintain, "discard", discard)
    monkeypatch.setattr(maintain, "proposed", proposed)
    return maintain.propose(SUITE, "token", "maintainer/x", Path("r.md"), "", {}), bodies


def test_a_commit_that_passes_its_checks_becomes_a_pull_request_with_the_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    found, bodies = proposal(monkeypatch, "a" * 40, None)

    assert found.pull_requests == ["https://github.com/RetroSpeedLab/retro-speedlab-suite/pull/1"]
    assert bodies == [("a" * 40, f"Fixed the stall.{maintain.CLAUDE_FOOTER}")]


def test_a_commit_that_fails_a_check_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    found, bodies = proposal(monkeypatch, "b" * 40, "uv run pytest")

    assert (found.pull_requests, bodies) == ([], [])
    assert found.dropped == [
        "No pull request for retro-speedlab-suite: `uv run pytest` failed in the final checks, "
        "so its commit was dropped."
    ]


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
