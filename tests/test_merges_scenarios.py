from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from repo_steward.inbox import Inbox
from repo_steward.merges import OTHER_WAITS, Merges
from repo_steward.notes import CONFLICT_NOTE, MERGED_NOTE
from repo_steward.reviews import OWNER_MERGE_NOTE, UNREVIEWED, VERDICT_NOTE
from tests.fake_discord import CHANNEL, OWNER, fake_of
from tests.test_inbox import PULL_REQUEST, notes
from tests.test_merges import (
    APPROVES,
    CANNOT,
    GREEN,
    HEAD,
    OBJECTS,
    OTHER,
    PULL,
    RED,
    FakeGithub,
    checked,
    held,
    watcher,
)

scenarios("merges.feature", "other_pulls.feature")

Desk = dict[str, Any]


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    quiet = held(datetime.now(UTC) - timedelta(hours=2))
    return {"monkeypatch": monkeypatch, "tmp_path": tmp_path, "quiet": quiet, "command": APPROVES}


@given("the steward opened a pull request for the owner's thread")
def opened(desk: Desk) -> None:
    desk["github"] = FakeGithub(desk["monkeypatch"], [])


@given("another session opened a pull request from the branch fix/search-silence")
def other_opened(desk: Desk) -> None:
    desk["github"] = FakeGithub(desk["monkeypatch"], [])
    desk["github"].pull = OTHER


@given("the pull request conflicts with main, so CI never ran")
def conflicting(desk: Desk) -> None:
    desk["github"].mergeable = False


@given("CI passed")
def passed(desk: Desk) -> None:
    desk["github"].runs = [GREEN]


@given("CI failed")
def failed(desk: Desk) -> None:
    desk["github"].runs = [RED]


@given("CI still runs")
def running(desk: Desk) -> None:
    desk["github"].runs = [{**GREEN, "conclusion": None}]


@given("the pull request's description names no review")
def no_review(desk: Desk) -> None:
    desk["github"].pull = {**PULL, "body": None}


@given("the pull request changes .github/workflows/ci.yml")
def owners_path(desk: Desk) -> None:
    desk["github"].files = ["src/app.py", ".github/workflows/ci.yml"]


@given("the repository names no review")
def unreviewed(desk: Desk) -> None:
    desk["command"] = None


@given("Codex approves")
def approves(desk: Desk) -> None:
    desk["command"] = APPROVES


@given("Codex objects")
def objects(desk: Desk) -> None:
    desk["command"] = OBJECTS


@given("Codex cannot run")
def cannot(desk: Desk) -> None:
    desk["command"] = CANNOT


@given("a quiet window began ten minutes ago")
def quiet(desk: Desk) -> None:
    desk["quiet"] = held(datetime.now(UTC) - timedelta(minutes=10))


@given("the steward checked its pull requests")
@when("the steward checks its pull requests")
@when("the steward restarts and checks its pull requests")
def check(desk: Desk) -> None:
    owner_inbox, watch = watcher(desk["tmp_path"], desk["quiet"], desk["command"])
    checked(watch)
    desk["inbox"], desk["watch"] = owner_inbox, watch


@when("the steward checks its pull requests again")
def check_again(desk: Desk) -> None:
    desk["mention"] = desk["watch"].reviews.held[PULL_REQUEST].mention
    checked(desk["watch"])


@when("the pull request is merged by hand")
def merged_by_hand(desk: Desk) -> None:
    desk["github"].open = False


@when("the pull request gets a new head")
def new_head(desk: Desk) -> None:
    desk["github"].pull = {**PULL, "head": {**HEAD, "sha": "abc999"}}


@then("the owner's mention of the held head is deleted")
def mention_deleted(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    assert fake_of(owner_inbox.channel).deleted == [f"{CHANNEL}/messages/{desk['mention']}"]


@when("the steward checks its pull requests twice")
def check_twice(desk: Desk) -> None:
    check(desk)
    checked(desk["watch"])


@when("the thread's next pull request draws an objection too")
def next_objected(desk: Desk) -> None:
    url = PULL_REQUEST.replace("/pull/7", "/pull/8")
    desk["github"].pull = {**PULL, "number": 8, "html_url": url, "head": {**HEAD, "sha": "abc124"}}
    desk["inbox"].threads.note("101", f"Pull request: <{url}>\nDone again.")
    checked(desk["watch"])
    checked(desk["watch"])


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
    note = OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=".github/workflows/ci.yml", reason=UNREVIEWED)
    assert notes(desk["inbox"], "101").count(note) == 1


@then("the pull request and its thread carry Codex's verdict once")
def verdict_told(desk: Desk) -> None:
    note = VERDICT_NOTE.format(url=PULL_REQUEST, paths=".github/workflows/ci.yml", answer="APPROVE\nThe guard holds.")
    assert desk["github"].comments == [(7, note)] and notes(desk["inbox"], "101").count(note) == 1


@then("the pull request is closed and the thread is queued again with Codex's objection")
def objection_queued(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    [request] = owner_inbox.state.pending
    assert desk["github"].closed == [7] and desk["github"].merged == []
    assert "The guard is gone." in request.text


@then("the owner is not mentioned")
def owner_not_mentioned(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    assert all(body["allowed_mentions"] != {"users": [OWNER]} for _, body in fake_of(owner_inbox.channel).posted)


@then("the owner is mentioned once with the pull request and the paths")
def owner_mentioned(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    posted = fake_of(owner_inbox.channel).posted
    [mention] = [body["content"] for _, body in posted if body["allowed_mentions"] == {"users": [OWNER]}]
    headline, title, changes, step = mention.splitlines()
    url, number = desk["github"].pull["html_url"], desk["github"].pull["number"]
    assert headline == f"<@{OWNER}> 🔐 [#{number}](<{url}>) waits for your merge"
    assert title == desk["github"].pull["title"]
    assert (
        changes.startswith("It changes .github/workflows/ci.yml, and Codex ")
        and step == "👉 Merge or close it on GitHub."
    )


@then("the pull request is closed and the thread is queued again to start from the current main")
def started_again(desk: Desk) -> None:
    owner_inbox: Inbox = desk["inbox"]
    [request] = owner_inbox.state.pending
    assert desk["github"].closed == [7] and desk["github"].merged == []
    assert desk["github"].deleted == ["maintainer/2026-11-24T1500"]
    assert "conflicts with main" in request.text and "current main" in request.text
    assert CONFLICT_NOTE.format(url=PULL_REQUEST) in notes(owner_inbox, "101")


@then("the other pull request is merged")
def other_merged(desk: Desk) -> None:
    assert desk["github"].merged == [9] and desk["github"].deleted == ["fix/search-silence"]


@then("the other pull request stays open")
def other_open(desk: Desk) -> None:
    assert desk["github"].merged == [] and desk["github"].closed == [] and desk["github"].deleted == []


def shown(desk: Desk) -> list[str]:
    owner_inbox: Inbox = desk["inbox"]
    return [line for line in owner_inbox.digest.day.lines["Decided"].values() if "waits for its author" in line]


@then("the digest says once that it conflicts with main")
def told_conflict(desk: Desk) -> None:
    assert shown(desk) == [
        OTHER_WAITS.format(url=OTHER["html_url"], reason="it conflicts with main").removeprefix("🧑 ")
    ]


@then("the digest says once that its CI failed")
def told_red(desk: Desk) -> None:
    assert shown(desk) == [
        OTHER_WAITS.format(url=OTHER["html_url"], reason="its CI failed: CI https://github.com/x/runs/1").removeprefix(
            "🧑 "
        )
    ]
