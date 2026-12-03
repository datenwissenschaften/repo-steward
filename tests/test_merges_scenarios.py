from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from repo_steward.inbox import Inbox
from repo_steward.interface.lifecycle import MERGED_NOTE
from repo_steward.merges import OWNER_MERGE_NOTE, Merges
from tests.test_inbox import OWNER, PULL_REQUEST, FakeDiscord, posted, said
from tests.test_merges import GREEN, HEAD, PULL, RED, FakeGithub, checked, held, watcher

scenarios("merges.feature")

Desk = dict[str, Any]


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    return {"monkeypatch": monkeypatch, "tmp_path": tmp_path, "quiet": held(datetime.now(UTC) - timedelta(hours=2))}


@given("the steward opened a pull request for the owner's thread")
def opened(desk: Desk) -> None:
    desk["discord"] = FakeDiscord(desk["monkeypatch"], [posted("101", OWNER, "Make the HUD clock bigger")])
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
    assert said("101", MERGED_NOTE.format(url=PULL_REQUEST)) in desk["discord"].written()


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
    note = said("101", OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=".github/workflows/ci.yml"))
    assert [call for call in desk["discord"].written() if call == note] == [note]
