from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from repo_steward.console.lifecycle import MERGED_NOTE
from repo_steward.inbox import Inbox
from repo_steward.merges import OWNER_MERGE_NOTE, Merges
from repo_steward.reviews import APPROVED
from tests.test_inbox import PULL_REQUEST, notes
from tests.test_merges import GREEN, HEAD, PULL, RED, FakeGithub, checked, held, watcher

scenarios("merges.feature")

Desk = dict[str, Any]


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    return {"monkeypatch": monkeypatch, "tmp_path": tmp_path, "quiet": held(datetime.now(UTC) - timedelta(hours=2))}


@given("the steward opened a pull request for the owner's thread")
def opened(desk: Desk) -> None:
    desk["github"] = FakeGithub(desk["monkeypatch"], [])


@given("CI passed")
def passed(desk: Desk) -> None:
    desk["github"].runs = [GREEN]


@given("CI failed")
def failed(desk: Desk) -> None:
    desk["github"].runs = [RED]


@given("the review approved an older commit")
def older(desk: Desk) -> None:
    desk["github"].pull = {**PULL, "head": {**HEAD, "sha": "def456"}}


@given("the pull request names an approval by Claude instead of Codex")
def claude_approved(desk: Desk) -> None:
    desk["github"].pull = {**PULL, "body": f"Fixed.\n\n{APPROVED.format(reviewer='Claude', commit='abc123')}: right."}


@given("the pull request changes .github/workflows/ci.yml")
def owners_path(desk: Desk) -> None:
    desk["github"].files = ["src/app.py", ".github/workflows/ci.yml"]


@given("a quiet window began ten minutes ago")
def quiet(desk: Desk) -> None:
    desk["quiet"] = held(datetime.now(UTC) - timedelta(minutes=10))


@when("the steward checks its pull requests")
def check(desk: Desk) -> None:
    owner_inbox, watch = watcher(desk["tmp_path"], desk["quiet"])
    checked(watch)
    desk["inbox"], desk["watch"] = owner_inbox, watch


@then("the pull request is merged and its thread is told")
def merged(desk: Desk) -> None:
    assert desk["github"].merged == [7]
    assert MERGED_NOTE.format(url=PULL_REQUEST) in notes(desk["inbox"], "101")


@then("the pull request is closed and the thread is queued again with the log")
def queued_again(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    [request] = owner_inbox.state.pending
    assert desk["github"].closed == [7] and desk["github"].merged == []
    assert "java.lang.OutOfMemoryError" in request.text


@then("the pull request is not merged")
def not_merged(desk: Desk) -> None:
    watch: Merges = desk["watch"]
    assert desk["github"].merged == [] and watch.repository.name == "RetroSpeedLab/retro-speedlab-core"


@then("the thread hears once that it needs the owner's merge")
def owner_told(desk: Desk) -> None:
    checked(desk["watch"])
    note = OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=".github/workflows/ci.yml")
    assert notes(desk["inbox"], "101").count(note) == 1
