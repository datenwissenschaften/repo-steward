from concurrent.futures import Future
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from loguru import logger

from repo_steward.approvals import deny
from repo_steward.backend import decision_url
from repo_steward.console import workbench as workbench_module
from repo_steward.console.a2ui import LABEL
from repo_steward.console.actions import FAILED, GONE, NEXT, PAUSED, RUNNING, STALE, UNDECIDED, UNKNOWN, Actions
from repo_steward.console.cards import CHECK_LABEL
from repo_steward.console.display import Display
from repo_steward.console.lifecycle import CHECKING_NOTE, DENIED_NOTE, OPENED_NOTE, QUEUED_LINE, WORKING_NOTE
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.console.workbench import Workbench
from repo_steward.followups import Outcome
from repo_steward.interviews import Interviews
from repo_steward.proposals import Proposal, Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import OWNER_REQUEST, VERIFY, Request
from repo_steward.threads import CHECK_AGAIN, WORK_AGAIN
from tests.conftest import run_now
from tests.test_inbox import BUGSINK_ISSUE, PULL_REQUEST, FakeBugsink, board, notes

BACKEND = "https://api.example.com"
ZONE = ZoneInfo("Africa/Johannesburg")
NEEDS_OWNER = "🧑 The disk is full"
PULL_LINE = "🔀 PR #7 · CI passed"
RETIRE = Proposal("0a1b2c3d", "101", "main", ("retire",), "47 retired containers hold 9 GB")
ASKED = "🧑 Run `retire` on main?"

Components = dict[str, dict[str, Any]]


class Told(Display):
    def __init__(self) -> None:
        super().__init__()
        self.told: list[str] = []

    def tell(self, text: str) -> None:
        self.told.append(text)
        super().tell(text)


@dataclass(slots=True, frozen=True)
class Bench:
    workbench: Workbench
    actions: Actions
    display: Told
    issue: str
    approved: list[str]

    def press(self, *pressed: tuple[str, str]) -> None:
        for name, thread in pressed:
            self.actions.handle(self.display, name, {"thread": thread})

    def decide(self, *components: str) -> None:
        for component in components:
            self.actions.handle(self.display, "decided", {"component": component})

    def pending(self) -> list[str]:
        return [request.thread for request in self.workbench.inbox.state.pending]

    def card(self, thread: str) -> Components:
        [surface] = [shown for shown in self.display.screen.board.surfaces if shown.id == f"item-{thread}"]
        return {component["id"]: component for component in surface.components}


def passed(token: str, repository: str, number: str) -> tuple[str, str, str | None]:
    return "feat: clock", "CI passed", None


def bench(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, needs_owner: bool) -> Bench:
    owner_inbox, issues = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    issues.poll()
    owner_inbox.threads.open("101", "Make the HUD clock bigger\nOn phones", False, False)
    said = (
        [NEEDS_OWNER]
        if needs_owner
        else [f"Pull request: <{PULL_REQUEST}>\nDone.", OPENED_NOTE.format(url=PULL_REQUEST)]
    )
    for note in said:
        owner_inbox.threads.note("101", note)
    monkeypatch.setattr(workbench_module, "pull_state", passed)
    sessions = Sessions(owner_inbox, lambda request: Outcome((), (), "done"), lambda: False, lambda thread: None)
    proposals = Proposals(tmp_path / "proposals")
    approved: list[str] = []

    def approve(proposal: str) -> None:
        proposals.take(proposal)
        approved.append(proposal)

    display = Told()
    shortcuts = Shortcuts((), httpx.HTTPTransport())
    interviews = Interviews(run_now, owner_inbox.threads, timedelta(minutes=20))
    workbench = Workbench(
        owner_inbox, sessions, issues, proposals, display, ("token", BACKEND), shortcuts, ZONE, interviews
    )
    workbench.poll()
    actions = Actions(workbench, proposals, (approve, partial(deny, proposals, owner_inbox.threads)))
    return Bench(workbench, actions, display, issues.shown["a1b2"].thread, approved)


# the buttons in sight, then those in the card's menu
def labels(card: Components) -> list[str]:
    sight = [child for child in card["actions"]["children"] if child != "menu"] if "actions" in card else []
    tucked = card["menu_items"]["children"] if "menu_items" in card else []
    return [card[LABEL.format(id=child)]["text"] for child in [*sight, *tucked]]


def texts(card: Components) -> str:
    return "\n".join(str(component["text"]) for component in card.values() if "text" in component)


def test_each_card_shows_its_state_and_only_its_buttons(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    shown = desk.display.screen.board
    desk.workbench.poll()

    assert desk.display.screen.board == shown
    issue = desk.card(desk.issue)
    assert labels(issue) == ["Work on it now", "Dismiss"]
    assert issue["work"]["action"] == {"event": {"name": "work", "context": {"thread": desk.issue}}}
    assert issue["title"]["action"] == {"event": {"name": "open", "context": {"thread": desk.issue}}}
    assert "PR #7 · feat: clock · CI passed" in texts(desk.card("101"))
    assert labels(desk.card("101")) == []
    assert shown.surfaces[0].id == "compose"


def test_work_on_it_again_starts_at_once_with_the_thread_and_the_card_says_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    assert labels(desk.card("101")) == ["Retry", CHECK_LABEL, "Dismiss"]
    desk.press(("work", "101"))

    assert desk.pending() == ["101", desk.issue]
    request = desk.workbench.inbox.state.pending[0]
    assert request.source == OWNER_REQUEST and request.text.startswith(WORK_AGAIN)
    assert NEEDS_OWNER in request.text
    assert desk.workbench.sessions.working_on("101")
    assert WORKING_NOTE in notes(desk.workbench.inbox, "101")
    assert desk.card("101")["headline"]["text"] == WORKING_NOTE
    assert labels(desk.card("101")) == []
    assert desk.display.told == []


def test_only_a_card_that_needs_the_owner_offers_done(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("check", "101"))

    assert labels(desk.card("101")) == []
    assert CHECK_LABEL not in labels(desk.card(desk.issue))
    assert desk.pending() == [desk.issue]
    assert desk.display.told == [STALE.format(line=PULL_LINE)]


def test_done_queues_a_check_of_the_thread_and_the_card_says_checking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    assert desk.card("101")["check"]["action"]["event"]["name"] == "check"
    desk.press(("check", "101"))

    request = desk.workbench.inbox.state.pending[0]
    assert request.source == VERIFY and request.text.startswith(CHECK_AGAIN)
    assert NEEDS_OWNER in request.text
    assert desk.workbench.sessions.working_on("101")
    assert desk.card("101")["headline"]["text"] == CHECKING_NOTE
    assert labels(desk.card("101")) == [] and desk.display.told == []


def test_the_result_of_the_check_replaces_checking_on_the_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def holds(request: Request) -> Outcome:
        return Outcome((), (), "✅ The disk has room again.")

    desk = bench(monkeypatch, tmp_path, True)
    sessions = desk.workbench.sessions
    sessions.handle = holds
    desk.press(("check", "101"))
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()
    desk.workbench.poll()

    assert desk.card("101")["headline"]["text"] == "✅ The disk has room again."
    assert labels(desk.card("101")) == ["Dismiss", "Work on it again"]


def test_a_double_press_queues_once_and_says_it_is_already_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    desk.press(("work", "101"), ("work", "101"))

    assert desk.pending() == ["101", desk.issue]
    assert desk.display.told == [RUNNING]


def test_work_on_it_while_another_session_runs_queues_it_next(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    sessions = desk.workbench.sessions
    sessions.running, sessions.current = Future(), desk.workbench.inbox.state.pending[0]
    desk.press(("work", "101"))

    assert desk.pending() == [desk.issue, "101"]
    assert desk.display.told == [NEXT]
    assert desk.card("101")["headline"]["text"] == QUEUED_LINE


def test_a_usage_limit_keeps_the_pause_and_says_until_when(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    until = datetime(2099, 1, 1, tzinfo=UTC)
    desk.workbench.sessions.paused_until = until
    desk.press(("work", "101"))

    assert desk.pending() == ["101", desk.issue]
    assert desk.workbench.sessions.paused() == until and desk.workbench.sessions.running is None
    assert desk.display.told == [PAUSED.format(until=until)]


def test_unknown_items_and_stale_buttons_get_a_reason(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("work", "99999999"), ("publish", "101"), ("work", "101"))

    assert desk.pending() == [desk.issue]
    assert desk.display.told == [GONE, UNKNOWN.format(name="publish"), STALE.format(line=PULL_LINE)]


def test_a_failing_action_is_reported_and_answered(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def broken(thread: str, source: str, lead: str) -> None:
        raise OSError("the disk is full")

    desk = bench(monkeypatch, tmp_path, True)
    monkeypatch.setattr(desk.workbench.inbox, "again", broken)
    errors: list[str] = []
    sink = logger.add(errors.append, level="ERROR")
    desk.press(("work", "101"))
    logger.remove(sink)

    [reply] = desk.display.told
    assert reply.startswith(FAILED.split("{")[0]) and "the disk is full" in reply
    assert len(errors) == 1 and "The owner's work failed" in errors[0]
    assert desk.pending() == [desk.issue]


def test_dismiss_removes_the_card_and_its_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("dismiss", desk.issue), ("work", desk.issue))

    assert f"item-{desk.issue}" not in [surface.id for surface in desk.display.screen.board.surfaces]
    assert desk.issue not in desk.workbench.inbox.threads.known and desk.pending() == []
    assert desk.display.told == [GONE]


def test_an_approval_the_backend_signed_runs_the_proposed_step_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.workbench.proposals.add(RETIRE)
    desk.workbench.poll()
    card = desk.card("101")
    assert ASKED in texts(card)
    url = decision_url(BACKEND, "approve_0a1b2c3d")
    assert card["approve_0"]["action"] == {"functionCall": {"@call": "openUrl", "args": {"url": url}}}
    desk.decide("approve_0a1b2c3d", "approve_0a1b2c3d")

    assert desk.approved == ["0a1b2c3d"]
    assert ASKED not in texts(desk.card("101"))
    assert desk.display.told == [UNDECIDED.format(component="approve_0a1b2c3d")]


def test_deny_drops_the_proposal_and_tells_the_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.workbench.proposals.add(RETIRE)
    desk.workbench.poll()
    assert desk.card("101")["actions"]["children"][:2] == ["approve_0", "deny_0"]
    assert desk.card("101")["deny_0"]["action"]["functionCall"]["args"] == {
        "url": decision_url(BACKEND, "deny_0a1b2c3d")
    }
    desk.decide("deny_0a1b2c3d", "approve_0a1b2c3d")

    assert desk.approved == [] and desk.workbench.proposals.all() == []
    assert "approve_0" not in desk.card("101")
    assert DENIED_NOTE.format(step="retire", host="main") in notes(desk.workbench.inbox, "101")
    assert desk.display.told == [UNDECIDED.format(component="approve_0a1b2c3d")]
