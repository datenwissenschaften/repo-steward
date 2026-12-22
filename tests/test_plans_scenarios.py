import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward.plans import RETRY_AFTER
from repo_steward.state import Stop
from tests.test_plans import NOTHING, SUITE_PLAN, FakeGithub, Runner
from tests.test_plans import says as plan_says

scenarios("plans.feature")

PAUSED_THREAD = "5a5a5a5a"
MOVED_OUT = "# Suite\n\n## Phase 3, after phase 2\n1. **Typed backend:** pyright excludes the backend.\n"
OLD_PLANS = ("autonomy", "game-ratings", "music-ab", "python-web", "recap", "suite")
OWNER_THREAD = "0000aaaa"

Desk = dict[str, Any]


def stamp_of(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    return {"monkeypatch": monkeypatch, "tmp_path": tmp_path, "github": FakeGithub(monkeypatch)}


@given("the suite plan paused in a thread an hour ago")
def paused(desk: Desk) -> None:
    runner = Runner(desk["tmp_path"], {"suite": SUITE_PLAN}, NOTHING)
    runner.inbox.threads.open(PAUSED_THREAD, "⏸️ suite paused: a step failed twice. Retry?", False, None)
    runner.plans.work.stopped = [Stop("suite", PAUSED_THREAD, stamp_of(datetime.now(UTC) - timedelta(hours=1)))]
    desk["runner"] = runner


@given("the plan's steps moved out of its Steps")
def moved_out(desk: Desk) -> None:
    desk["runner"].texts = {"suite": MOVED_OUT}


@given("the plan's file is deleted")
def deleted(desk: Desk) -> None:
    desk["runner"].texts = {}


@given("a day has passed since the plan paused")
def a_day_later(desk: Desk) -> None:
    [stop] = desk["runner"].plans.work.stopped
    since = datetime.now(UTC) - RETRY_AFTER - timedelta(minutes=1)
    desk["runner"].plans.work.stopped = [Stop(stop.name, stop.thread, stamp_of(since))]


@given("the plan's step keeps failing")
def keeps_failing(desk: Desk) -> None:
    desk["runner"].outcome = NOTHING


@when("the steward polls the plans")
def polls(desk: Desk) -> None:
    desk["runner"].poll()


@when("the steward polls the plans twice")
def polls_twice(desk: Desk) -> None:
    desk["runner"].poll()
    desk["runner"].poll()


@when(parsers.parse('the owner says "{said}"'))
def says(desk: Desk, said: str) -> None:
    desk["github"].files = {"docs/suite-implementation-plan.md"}
    plan_says(desk["runner"], said)


@then("the plan is no longer paused and its thread is deleted")
def lifted(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    assert runner.plans.work.stopped == [] and PAUSED_THREAD not in runner.inbox.threads.known
    assert PAUSED_THREAD not in json.loads(runner.inbox.path.read_text(encoding="utf-8"))["threads"]


@then("the plan stays paused in its thread and no session starts")
def stays(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    assert [stop.name for stop in runner.plans.work.stopped] == ["suite"]
    assert PAUSED_THREAD in runner.inbox.threads.known and runner.requests == []


@then("a session works on the plan's next step")
def works(desk: Desk) -> None:
    [request] = desk["runner"].requests
    assert "docs/suite-implementation-plan.md" in request


@then("the plan is paused again in a new thread")
def paused_again(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    [stop] = runner.plans.work.stopped
    assert len(runner.requests) == 2 and stop.name == "suite"
    assert list(runner.inbox.threads.known) == [stop.thread] and stop.thread != PAUSED_THREAD


def old_thread(text: str) -> dict[str, Any]:
    return {"alert": False, "text": text, "opened": "2026-12-05T08:00:00+00:00", "notes": []}


@given("an inbox saved by repo-steward 0.4 with six paused plans and their threads")
def old_inbox(desk: Desk) -> None:
    threads = {
        f"{index:08x}": old_thread(f"⏸️ {name} paused: a step failed twice. Retry?\nNothing changed.")
        for index, name in enumerate(OLD_PLANS[:-1], start=1)
    }
    threads[f"{len(OLD_PLANS):08x}"] = old_thread(f"⏸️ The {OLD_PLANS[-1]} plan paused: a step failed twice")
    threads[OWNER_THREAD] = old_thread("Fix the HUD")
    plans = {"paused": False, "first": None, "plan": "suite", "step": "1. x", "pull": None, "note": None}
    document = {
        "pending": [],
        "threads": threads,
        "plans": {**plans, "failures": 0, "stopped": list(OLD_PLANS)},
        "notices": [],
    }
    (desk["tmp_path"] / "inbox.json").write_text(json.dumps(document), encoding="utf-8")


@when("the steward loads it")
def loads(desk: Desk) -> None:
    desk["loaded"] = datetime.now(UTC).replace(microsecond=0)
    desk["runner"] = Runner(desk["tmp_path"], {name: MOVED_OUT for name in OLD_PLANS}, NOTHING)


@then("each paused plan keeps its thread and counts as paused since the load")
def kept(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    stops = runner.plans.work.stopped
    assert [(stop.name, stop.thread) for stop in stops] == [
        (name, f"{index:08x}") for index, name in enumerate(OLD_PLANS, start=1)
    ]
    assert all(datetime.fromisoformat(stop.since) >= desk["loaded"] for stop in stops)


@then("the paused plans whose steps moved out lose their threads on the first poll")
def first_poll(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    runner.poll()
    assert runner.plans.work.stopped == [] and list(runner.inbox.threads.known) == [OWNER_THREAD]
