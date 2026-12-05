from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions
from pytest_bdd import given, scenarios, then, when

from repo_steward import codex, maintain
from repo_steward.bugsink import ALLOWED_TOOLS, Bugsink
from repo_steward.config import Config
from repo_steward.interviews import ALLOWED_TOOLS as INTERVIEW_TOOLS
from repo_steward.interviews import Interviews
from repo_steward.prompt import INTERVIEW, section
from repo_steward.repos import Repo
from repo_steward.reviews import APPROVED, Verdict
from repo_steward.threads import Threads
from tests.conftest import run_now
from tests.test_maintain import SUITE

scenarios("sessions.feature")

ISSUE = "b1"
TRACE = "ValueError: unknown button\n  File app.py, line 12"
COMMIT = "a" * 40
PULL_REQUEST = "https://github.com/RetroSpeedLab/retro-speedlab-suite/pull/1"

Desk = dict[str, Any]


class TracedBugsink(Bugsink):
    async def stacktrace(self, issue: str) -> str:
        return TRACE


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, config: Config) -> Desk:
    return {"monkeypatch": monkeypatch, "config": config, "asked": [], "reviewed": [], "bodies": []}


@given("a card for an issue of a code component in Bugsink")
def card(desk: Desk) -> None:
    monkeypatch: pytest.MonkeyPatch = desk["monkeypatch"]
    config: Config = desk["config"]
    assert config.bugsink is not None
    bugsink = TracedBugsink(config.bugsink, "bugsink-token")

    async def work(prompt: str, options: ClaudeAgentOptions, minutes: int) -> str:
        desk["asked"].append((prompt, options))
        return "Fixed the unknown button."

    def proposed(repo: Repo, token: str, branch: str, commit: str, body: str) -> str:
        desk["bodies"].append(body)
        return PULL_REQUEST

    def nothing(*arguments: object) -> None:
        return None

    for name in ("prepare", "install_skills", "agent_run", "discard", "failing_check", "publish_run"):
        monkeypatch.setattr(maintain, name, nothing)
    monkeypatch.setattr(codex, "require_agent_sign_in", nothing)
    monkeypatch.setattr(maintain, "secret", lambda name: "token")
    monkeypatch.setattr(maintain, "bugsink_of", lambda config: bugsink)
    monkeypatch.setattr(maintain, "synced", lambda config, token: SUITE)
    monkeypatch.setattr(maintain, "render", asked_of)
    monkeypatch.setattr(maintain, "work", work)
    monkeypatch.setattr(maintain, "changed", lambda repo, branch: True)
    monkeypatch.setattr(maintain, "read_as_agent", lambda path: "Fixed the unknown button.")
    monkeypatch.setattr(maintain, "agent_git", lambda repo, *arguments: COMMIT + "\n")
    monkeypatch.setattr(maintain, "proposed", proposed)
    desk["config"] = config.model_copy(update={"ops": None})


def reviewing(desk: Desk, approved: bool) -> None:
    def review(repo: Repo, commit: str, report: str) -> Verdict:
        desk["reviewed"].append(commit)
        return Verdict("Codex", approved, "Right and tested." if approved else "No test covers it.")

    desk["monkeypatch"].setattr(codex, "review", review)


def asked_of(config: Config, repo: Repo, token: str, message: str | None, report: Path, interviewing: bool) -> str:
    return "The owner's request." + section(INTERVIEW, interviewing)


@given("Codex approves the commit")
def approves(desk: Desk) -> None:
    reviewing(desk, True)


@given("Codex rejects the commit")
def rejects(desk: Desk) -> None:
    reviewing(desk, False)


@when("the steward works on the card")
def works(desk: Desk) -> None:
    said: list[str] = []
    where = maintain.Where("700", said.append, Interviews(run_now, Threads({}, print, print), timedelta(minutes=1)))
    desk["outcome"] = maintain.session(desk["config"], "2026-12-04T0100", "ValueError: unknown button", where, ISSUE)


@then("a Claude session with the Bugsink tools gets the issue and the stack trace of its newest event")
def claude_session(desk: Desk) -> None:
    [(prompt, options)] = desk["asked"]
    assert prompt.startswith("The owner's request.") and ISSUE in prompt and TRACE in prompt
    assert set(ALLOWED_TOOLS) <= set(options.allowed_tools)


@then("the session can interview the owner in the card's thread and is told when to")
def interviews_owner(desk: Desk) -> None:
    [(prompt, options)] = desk["asked"]
    assert set(INTERVIEW_TOOLS) <= set(options.allowed_tools) and "owner" in options.mcp_servers
    assert "## Interviews" in prompt and "never for routine work" in prompt.lower()


@then("Codex reviewed the commit")
def codex_reviewed(desk: Desk) -> None:
    assert desk["reviewed"] == [COMMIT]


@then("the pull request names the issue once")
def names_the_issue(desk: Desk) -> None:
    [body] = desk["bodies"]
    assert desk["outcome"].pull_requests == (PULL_REQUEST,)
    assert body.count(f"Bugsink: {ISSUE}") == 1
    assert APPROVED.format(reviewer="Codex", commit=COMMIT) in body and body.endswith(maintain.CLAUDE_FOOTER)


@then("no pull request opens and the card hears why")
def dropped(desk: Desk) -> None:
    assert (desk["outcome"].pull_requests, desk["bodies"]) == ((), [])
    [reason] = desk["outcome"].dropped
    assert "Codex rejected `aaaaaaa`: No test covers it." in reason
