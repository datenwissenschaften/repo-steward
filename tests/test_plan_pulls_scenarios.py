from pathlib import Path
from typing import Any

import pytest
from pytest_bdd import given, scenarios, then, when

from tests.test_plans import DONE, OPEN_PULL, SUITE_PLAN, FakeGithub, Runner

scenarios("plan_pulls.feature")

Desk = dict[str, Any]


@pytest.fixture
def desk(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Desk:
    return {"github": FakeGithub(monkeypatch), "runner": Runner(tmp_path, {"suite": SUITE_PLAN}, DONE)}


@given("a plan session opened a pull request")
def opened(desk: Desk) -> None:
    desk["runner"].poll()
    desk["github"].pulls, desk["github"].runs = [OPEN_PULL], []


@given("the pull request conflicts with main, so CI never ran")
def conflicting(desk: Desk) -> None:
    desk["github"].mergeable = False


@given("GitHub still computes whether the pull request conflicts")
def computing(desk: Desk) -> None:
    desk["github"].mergeable = None


@when("the steward polls the plans")
def polls(desk: Desk) -> None:
    desk["runner"].poll()


@then("the pull request is closed and its branch is deleted")
def closed(desk: Desk) -> None:
    assert (desk["github"].closed, desk["github"].deleted) == ([9], ["maintainer/2026-12-02T1000"])


@then("the next session works on the step again from the current main")
def again(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    assert len(runner.requests) == 2 and runner.plans.work.failures == 1
    assert "conflicts with main" in runner.requests[1] and "Start again from\nthe current main" in runner.requests[1]


@then("the pull request stays open and no other session starts")
def waits(desk: Desk) -> None:
    runner: Runner = desk["runner"]
    assert desk["github"].closed == [] and len(runner.requests) == 1 and runner.plans.work.failures == 0
