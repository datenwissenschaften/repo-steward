from concurrent.futures import Future
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from loguru import logger

from repo_steward.approvals import deny
from repo_steward.followups import Outcome
from repo_steward.interface import histories
from repo_steward.interface.buttons import FAILED, GONE, NEXT, PAUSED, RUNNING, STALE, Buttons
from repo_steward.interface.cards import CHECK, CHECK_LABEL
from repo_steward.interface.clicks import Click, DiscordClicks
from repo_steward.interface.components import CONTAINER
from repo_steward.interface.lifecycle import CHECKING_NOTE, DENIED_NOTE, OPENED_NOTE, WORKING_NOTE
from repo_steward.interface.workbench import Workbench
from repo_steward.proposals import Proposal, Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import OWNER_REQUEST, VERIFY, Request
from repo_steward.threads import CHECK_AGAIN, WORK_AGAIN
from tests.test_inbox import (
    ANSWER,
    API,
    BUGSINK_ISSUE,
    MESSAGES,
    OWNER,
    PULL_REQUEST,
    FakeBugsink,
    FakeDiscord,
    alert,
    board,
    posted,
    posted_text,
    said,
)

REQUEST_CARD = f"{API}/101/messages/{ANSWER}"
NEEDS_OWNER = "🧑 Needs the owner: the disk is full"


class FakeClicks(DiscordClicks):
    def __init__(self) -> None:
        super().__init__("https://api.example.com", "key")
        self.replies: list[tuple[str, str]] = []

    def reply(self, click: Click, text: str) -> None:
        self.replies.append((click.component, text))


@dataclass(slots=True, frozen=True)
class Bench:
    fake: FakeDiscord
    workbench: Workbench
    buttons: Buttons
    clicks: FakeClicks
    approved: list[str]

    def press(self, *pressed: tuple[str, str]) -> None:
        for number, (surface, component) in enumerate(pressed):
            self.buttons.arrived.put(Click(number, surface, component, "app", "token"))
        self.buttons.react(0)

    def pending(self) -> list[str]:
        return [request.thread for request in self.workbench.inbox.state.pending]

    def card(self, posted: str, edited: str) -> dict[str, Any]:
        sent = [call[2] for call in self.fake.calls if call[:2] in (("POST", posted), ("PATCH", edited))]
        found: dict[str, Any] = [body for body in sent if body["components"][0]["type"] == CONTAINER][-1]
        return found

    def request_card(self) -> dict[str, Any]:
        return self.card(f"{API}/101/messages", REQUEST_CARD)


def passed(token: str, repository: str, number: str) -> tuple[str, str, str | None]:
    return "feat: clock", "CI passed", None


def bench(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, needs_owner: bool) -> Bench:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger\nOn phones")])
    owner_inbox, issues = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    issues.poll()
    fake.messages.append(alert(ANSWER, "RETRO-SPEEDLAB-OPS-3 · error · Disk almost full"))
    owner_inbox.poll()
    owner_inbox.state.pending = [request for request in owner_inbox.state.pending if request.thread != "101"]
    opened = alert("150", f"Pull request: <{PULL_REQUEST}>\nDone."), alert("151", OPENED_NOTE.format(url=PULL_REQUEST))
    fake.threads["101"] = [alert("152", NEEDS_OWNER)] if needs_owner else list(opened)
    fake.active = {"101": "152" if needs_owner else "151"}
    monkeypatch.setattr(histories, "pull_state", passed)
    sessions = Sessions(owner_inbox, lambda request: Outcome((), (), "done"), lambda: False, lambda thread: None)
    proposals = Proposals(tmp_path / "proposals")
    approved: list[str] = []

    def approve(proposal: str) -> None:
        proposals.take(proposal)
        approved.append(proposal)

    workbench = Workbench(owner_inbox, sessions, issues, "token", proposals)
    clicks = FakeClicks()
    workbench.poll()
    buttons = Buttons(workbench, clicks, approve, partial(deny, proposals, owner_inbox.threads))
    return Bench(fake, workbench, buttons, clicks, approved)


def labels(body: dict[str, Any]) -> list[str]:
    [container] = body["components"]
    last = container["components"][-1]
    return [button["label"] for button in last["components"]] if last["type"] == 1 else []


def test_each_card_reaches_discord_once_in_its_state(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    calls = len(desk.fake.calls)
    desk.workbench.poll()

    assert [call for call in desk.fake.calls[calls:] if call[0] != "GET"] == []
    issue = desk.card(MESSAGES, f"{MESSAGES}/{ANSWER}")
    assert labels(issue) == ["Work on it now", "Dismiss"]
    assert [button["custom_id"] for button in issue["components"][0]["components"][-1]["components"]] == [
        "maintainer:item_a1b2:work",
        "maintainer:item_a1b2:dismiss",
    ]
    request = desk.request_card()
    assert "🔀 PR #7 · CI passed" in posted_text(request)
    assert labels(request) == ["PR #7"]


def test_work_on_it_again_starts_at_once_with_the_thread_and_the_card_says_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    assert labels(desk.request_card()) == [CHECK_LABEL, "Work on it again", "Dismiss"]
    desk.press(("item_101", "work"))

    assert desk.pending() == ["101", ANSWER]
    request = desk.workbench.inbox.state.pending[0]
    assert request.source == OWNER_REQUEST and request.text.startswith(WORK_AGAIN)
    assert NEEDS_OWNER in request.text
    assert desk.workbench.sessions.working_on("101")
    assert said("101", WORKING_NOTE) in desk.fake.written()
    assert f"-# {WORKING_NOTE}\n" in posted_text(desk.request_card())
    assert labels(desk.request_card()) == []
    assert desk.clicks.replies == []


def test_only_a_card_that_needs_the_owner_offers_done(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("item_101", CHECK))

    assert labels(desk.request_card()) == ["PR #7"]
    assert CHECK_LABEL not in labels(desk.card(MESSAGES, f"{MESSAGES}/{ANSWER}"))
    assert desk.pending() == [ANSWER]
    assert desk.clicks.replies == [(CHECK, STALE.format(line="🔀 PR #7 · CI passed"))]


def test_done_queues_a_check_of_the_thread_and_the_card_says_checking(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    [container] = desk.request_card()["components"]
    assert container["components"][-1]["components"][0]["custom_id"] == f"maintainer:item_101:{CHECK}"
    desk.press(("item_101", CHECK))

    request = desk.workbench.inbox.state.pending[0]
    assert request.source == VERIFY and request.text.startswith(CHECK_AGAIN)
    assert NEEDS_OWNER in request.text
    assert desk.workbench.sessions.working_on("101")
    assert f"-# {CHECKING_NOTE}\n" in posted_text(desk.request_card())
    assert labels(desk.request_card()) == [] and desk.clicks.replies == []


def test_the_result_of_the_check_replaces_checking_on_the_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def holds(request: Request) -> Outcome:
        return Outcome((), (), "✅ The disk has room again.")

    desk = bench(monkeypatch, tmp_path, True)
    sessions = desk.workbench.sessions
    sessions.handle = holds
    desk.press(("item_101", CHECK))
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()
    assert said("101", "✅ The disk has room again.") in desk.fake.written()
    desk.fake.threads["101"].append(alert("153", "✅ The disk has room again."))
    desk.fake.active = {"101": "153"}
    desk.workbench.poll()

    assert "-# ✅ The disk has room again.\n" in posted_text(desk.request_card())
    assert labels(desk.request_card()) == ["Work on it again", "Dismiss"]


def test_a_double_press_queues_once_and_says_it_is_already_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    desk.press(("item_101", "work"), ("item_101", "work"))

    assert desk.pending() == ["101", ANSWER]
    assert desk.clicks.replies == [("work", RUNNING)]


def test_work_on_it_while_another_session_runs_queues_it_next(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    sessions = desk.workbench.sessions
    sessions.running, sessions.current = Future(), desk.workbench.inbox.state.pending[0]
    desk.press(("item_101", "work"))

    assert desk.pending() == [ANSWER, "101"]
    assert desk.clicks.replies == [("work", NEXT)]
    assert "-# 🔧 Working on it · queued" in posted_text(desk.request_card())


def test_a_usage_limit_keeps_the_pause_and_says_until_when(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    until = datetime(2099, 1, 1, tzinfo=UTC)
    desk.workbench.sessions.paused_until = until
    desk.press(("item_101", "work"))

    assert desk.pending() == ["101", ANSWER]
    assert desk.workbench.sessions.paused() == until and desk.workbench.sessions.running is None
    assert desk.clicks.replies == [("work", PAUSED.format(until=until))]


def test_unknown_items_and_stale_buttons_get_a_reason(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("item_999", "work"), ("article_x", "publish"), ("item_101", "work"))

    assert desk.pending() == [ANSWER]
    assert desk.clicks.replies == [
        ("work", GONE),
        ("publish", GONE),
        ("work", STALE.format(line="🔀 PR #7 · CI passed")),
    ]


def test_a_failing_click_is_reported_and_answered(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    desk.fake.refused = {f"{API}/101/messages"}
    errors: list[str] = []
    sink = logger.add(errors.append, level="ERROR")
    desk.press(("item_101", "work"))
    logger.remove(sink)

    [(component, reply)] = desk.clicks.replies
    assert component == "work" and reply.startswith(FAILED.split("{")[0]) and "400 Bad Request" in reply
    assert len(errors) == 1 and "The click on work of item_101 failed" in errors[0]
    assert desk.pending() == [ANSWER]


def test_dismiss_deletes_the_card_and_its_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.press(("item_a1b2", "dismiss"), ("item_a1b2", "work"))

    assert ("DELETE", f"{MESSAGES}/{ANSWER}", None) in desk.fake.calls
    assert ANSWER not in desk.workbench.inbox.threads.known and desk.pending() == []
    assert desk.clicks.replies == [("work", GONE)]


def test_approve_runs_the_proposed_step_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.workbench.proposals.add(Proposal("0a1b2c3d", "101", "main", ("retire",), "47 retired containers hold 9 GB"))
    desk.workbench.poll()
    asked = "🧑 Needs you on main: `retire`, because 47 retired containers hold 9 GB"
    assert asked in posted_text(desk.request_card())
    desk.press(("item_101", "approve_0a1b2c3d"), ("item_101", "approve_0a1b2c3d"))

    assert desk.approved == ["0a1b2c3d"]
    assert asked not in posted_text(desk.request_card())
    assert desk.clicks.replies == [("approve_0a1b2c3d", STALE.format(line="🔀 PR #7 · CI passed"))]


def test_clicks_wait_for_the_first_poll(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, True)
    desk.workbench.shown = None
    desk.press(("item_101", "work"))

    assert not desk.buttons.arrived.empty() and desk.clicks.replies == []


def test_deny_drops_the_proposal_and_tells_the_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    desk = bench(monkeypatch, tmp_path, False)
    desk.workbench.proposals.add(Proposal("0a1b2c3d", "101", "main", ("retire",), "47 retired containers hold 9 GB"))
    desk.workbench.poll()
    [container] = desk.request_card()["components"]
    decision = next(part for part in container["components"] if part["type"] == 1)["components"]
    shown = [button["custom_id"] for button in decision]
    assert shown == ["maintainer:item_101:approve_0a1b2c3d", "maintainer:item_101:deny_0a1b2c3d"]
    desk.press(("item_101", "deny_0a1b2c3d"), ("item_101", "approve_0a1b2c3d"))

    denied = DENIED_NOTE.format(step="retire", host="main")
    assert desk.approved == [] and desk.workbench.proposals.all() == []
    assert "approve_0a1b2c3d" not in str(desk.request_card())
    assert denied in [posted_text(body) for _, path, body in desk.fake.written() if path == f"{API}/101/messages"]
    assert desk.clicks.replies == [("approve_0a1b2c3d", STALE.format(line="🔀 PR #7 · CI passed"))]
