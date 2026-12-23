from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward import maintain
from repo_steward.bugsink import ALLOWED_TOOLS, Bugsink
from repo_steward.config import Config
from repo_steward.escalations import ALLOWED_TOOLS as ESCALATION_TOOLS
from repo_steward.prompt import DISCORD
from repo_steward.repos import Repo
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
    return {"monkeypatch": monkeypatch, "config": config, "asked": [], "bodies": []}


@given("a thread for an issue of a code component in Bugsink")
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

    for name in ("prepare", "install_skills", "agent_run", "discard", "publish_run"):
        monkeypatch.setattr(maintain, name, nothing)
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


def asked_of(config: Config, repo: Repo, token: str, message: str | None, report: Path) -> str:
    return "The owner's request." + DISCORD.read_text(encoding="utf-8")


@given("the commit passes the repository's checks")
def passes(desk: Desk) -> None:
    desk["monkeypatch"].setattr(maintain, "failing_check", lambda repo, environment: None)


@given(parsers.parse('the commit fails the check "{check}"'))
def fails(desk: Desk, check: str) -> None:
    desk["monkeypatch"].setattr(maintain, "failing_check", lambda repo, environment: check)


@when("the steward works on the thread")
def works(desk: Desk) -> None:
    said: list[str] = []
    desk["outcome"] = maintain.session(
        desk["config"], "2026-12-04T0100", "ValueError: unknown button", (said.append, said.append), ISSUE
    )


@then("a Claude session with the Bugsink tools gets the issue and the stack trace of its newest event")
def claude_session(desk: Desk) -> None:
    [(prompt, options)] = desk["asked"]
    assert prompt.startswith("The owner's request.") and ISSUE in prompt and TRACE in prompt
    assert set(ALLOWED_TOOLS) <= set(options.allowed_tools)


@then("the session can escalate to the owner and is told when to")
def escalates(desk: Desk) -> None:
    [(prompt, options)] = desk["asked"]
    assert set(ESCALATION_TOOLS) <= set(options.allowed_tools) and "owner" in options.mcp_servers
    assert "## Escalations" in prompt and "money_or_account" in prompt


@then("the pull request names the issue once")
def names_the_issue(desk: Desk) -> None:
    [body] = desk["bodies"]
    assert desk["outcome"].pull_requests == (PULL_REQUEST,)
    assert body.count(f"Bugsink: {ISSUE}") == 1
    assert body.startswith("Fixed the unknown button.") and body.endswith(maintain.CLAUDE_FOOTER)


@then("no pull request opens and the thread hears why")
def dropped(desk: Desk) -> None:
    assert (desk["outcome"].pull_requests, desk["bodies"]) == ((), [])
    [reason] = desk["outcome"].dropped
    assert "`uv run pytest` failed in the final checks" in reason
