import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from claude_agent_sdk import ClaudeAgentOptions

from repo_steward import issues as issues_module
from repo_steward import summary
from repo_steward.bugsink import Bugsink
from repo_steward.config import Bugsink as BugsinkSettings
from repo_steward.console.lifecycle import (
    OPENED_NOTE,
    OWNER_NOTE,
    PAUSED_NOTE,
    REGRESSED_NOTE,
    RETRY_NOTE,
    WORKING_NOTE,
)
from repo_steward.followups import AGAIN, TWICE, Outcome
from repo_steward.inbox import QUEUED, STATE_FILE, Inbox
from repo_steward.issues import BACKLOG_HEADING, ISSUES_FILE, Issue, IssueBoard, load_board
from repo_steward.limits import CLAUDE, UsageLimit
from repo_steward.sessions import RUN_FAILED, Sessions
from repo_steward.state import ALERT, OWNER_REQUEST, VERIFY, Request, load_state
from repo_steward.summary import Summaries
from repo_steward.threads import CHECK_AGAIN, FOLLOW_UP

SERVER = ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-")
PULL_REQUEST = "https://github.com/RetroSpeedLab/retro-speedlab-core/pull/7"


class Pushes(list[tuple[str, str, str]]):
    def __call__(self, tag: str, title: str, body: str) -> None:
        self.append((tag, title, body))


def inbox(tmp_path: Path) -> Inbox:
    return Inbox(tmp_path, lambda text: None, Pushes())


def pushes(owner_inbox: Inbox) -> Pushes:
    found = owner_inbox.threads.push
    assert isinstance(found, Pushes)
    return found


def notes(owner_inbox: Inbox, thread: str) -> list[str]:
    return [note.text for note in owner_inbox.threads.known[thread].notes]


def asked(owner_inbox: Inbox, text: str) -> str:
    owner_inbox.ask(text)
    return owner_inbox.state.pending[-1].thread


def runner(owner_inbox: Inbox, outcome: Outcome | None) -> Sessions:
    return Sessions(owner_inbox, lambda request: outcome, lambda: False, lambda thread: None)


def finished(sessions: Sessions) -> None:
    sessions.step()
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()


def test_an_owner_request_opens_a_thread_and_is_queued_and_kept(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    thread = asked(owner_inbox, "Fix the stuck search\nIt hangs")

    assert [request.text for request in owner_inbox.state.pending] == ["Fix the stuck search\nIt hangs"]
    assert list(load_state(tmp_path / STATE_FILE).threads) == [thread]
    assert pushes(owner_inbox) == []


def test_a_command_is_answered_as_a_notice_and_opens_no_thread(tmp_path: Path) -> None:
    owner_inbox = Inbox(tmp_path, lambda text: "▶️ Plans resume." if text == "resume plans" else None, Pushes())
    owner_inbox.ask("resume plans")

    assert owner_inbox.threads.known == {}
    assert [notice.text for notice in load_state(tmp_path / STATE_FILE).notices] == ["▶️ Plans resume."]


def test_a_finished_request_is_answered_with_its_pull_request_and_pushed(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    thread = asked(owner_inbox, "Fix it")
    finished(runner(owner_inbox, Outcome(pull_requests=(PULL_REQUEST,), dropped=(), summary="Fixed the search.")))
    answer = f"{OPENED_NOTE.format(url=PULL_REQUEST)}\nFixed the search."

    assert notes(owner_inbox, thread) == [WORKING_NOTE, answer]
    assert load_state(tmp_path / STATE_FILE).pending == []
    pushed = f"🔀 Opened [PR #7]({PULL_REQUEST})\nFixed the search."
    assert pushes(owner_inbox) == [(thread, "Fix it", pushed)]


def test_a_raising_request_is_retried_once_then_handed_to_the_owner(tmp_path: Path) -> None:
    error = RuntimeError("git clone failed")

    def broken(request: Request) -> Outcome | None:
        raise error

    owner_inbox = inbox(tmp_path)
    sessions = Sessions(owner_inbox, broken, lambda: False, lambda thread: None)
    thread = asked(owner_inbox, "Fix it")
    finished(sessions)
    reason = RUN_FAILED.format(error=error)

    assert RETRY_NOTE.format(reason=reason) in notes(owner_inbox, thread)
    [request] = owner_inbox.state.pending
    assert request.text == "Fix it" + AGAIN.format(reason=reason)
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()
    assert notes(owner_inbox, thread)[-1] == OWNER_NOTE.format(reason=TWICE.format(reason=reason))
    assert owner_inbox.state.pending == []


def test_a_result_is_kept_whole_without_workspace_paths_and_a_done_result_needs_no_owner(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    thread = asked(owner_inbox, "Fix it")
    long = "Add `UPTIME_URL` to the vault. See the [report](/workspace/agent/reports/x.md).\n" + "- detail\n" * 60
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary=long)))
    owner_inbox.queue(Request(OWNER_REQUEST, "again", thread, "Check it"))
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="✅ The secrets sync is green again.")))

    assert notes(owner_inbox, thread) == [
        WORKING_NOTE,
        OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault. See the report.\n" + "- detail\n" * 59 + "- detail"),
        WORKING_NOTE,
        "✅ The secrets sync is green again.",
    ]


def test_a_request_behind_another_is_told_in_its_thread(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    first = asked(owner_inbox, "First")
    second = asked(owner_inbox, "Second")

    assert notes(owner_inbox, first) == []
    assert notes(owner_inbox, second) == [QUEUED]


def test_a_busy_maintainer_tells_the_request_once_and_announces_its_work_once(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, None)
    thread = asked(owner_inbox, "Fix it")
    finished(sessions)
    finished(sessions)

    assert notes(owner_inbox, thread) == [WORKING_NOTE, QUEUED]
    assert [request.thread for request in owner_inbox.state.pending] == [thread]


def test_a_dropped_commit_is_queued_again_once(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    dropped = "No pull request for retro-speedlab-core: `uv run pytest -q` failed in the final checks"
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(dropped,), summary="Fixed the stall."))
    owner_inbox.pick_up("a1", "RETRO-SPEEDLAB-OPS-8 · Stall")
    finished(sessions)

    assert RETRY_NOTE.format(reason=dropped) in notes(owner_inbox, "a1")
    [request] = owner_inbox.state.pending
    assert request.text.endswith(AGAIN.format(reason=dropped))


def test_an_owner_reply_in_a_thread_continues_its_session_with_the_thread(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Found the cause."))
    thread = asked(owner_inbox, "Fix it")
    finished(sessions)
    owner_inbox.reply(thread, "Now fix it")
    [request] = owner_inbox.state.pending

    assert request.thread == thread
    assert request.text == FOLLOW_UP + "Fix it\n\nThe thread so far, oldest first:\n" + (
        f"Maintainer: {WORKING_NOTE}\n\nMaintainer: {OWNER_NOTE.format(reason='Found the cause.')}\n\nOwner: Now fix it"
    )


def test_a_dismissed_request_goes_with_its_thread(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    thread = asked(owner_inbox, "Fix it")
    owner_inbox.dismiss(thread)

    assert load_state(tmp_path / STATE_FILE).pending == []
    assert load_state(tmp_path / STATE_FILE).threads == {}


def test_a_dismissed_running_request_posts_no_answer(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Fixed the stall."))
    thread = asked(owner_inbox, "Fix it")
    sessions.step()
    owner_inbox.dismiss(thread)
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()

    assert thread not in owner_inbox.threads.known
    assert pushes(owner_inbox) == []


def test_work_on_it_now_moves_the_item_ahead_of_the_waiting_ones_and_keeps_a_pause(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, None)
    first, second, third = (asked(owner_inbox, text) for text in ("A", "B", "C"))
    sessions.running = sessions.executor.submit(lambda: None)
    sessions.paused_until = datetime(2099, 1, 1, tzinfo=UTC)
    sessions.prefer(third)

    assert [request.thread for request in load_state(tmp_path / STATE_FILE).pending] == [first, third, second]
    assert sessions.paused() == datetime(2099, 1, 1, tzinfo=UTC)


def test_a_usage_limit_keeps_the_request_and_pauses_without_a_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    until = datetime(2099, 1, 1, tzinfo=UTC)

    def limit(request: Request) -> Outcome | None:
        raise UsageLimit(CLAUDE, until)

    errors: list[str] = []
    monkeypatch.setattr("repo_steward.sessions.logger.error", errors.append)
    owner_inbox = inbox(tmp_path)
    sessions = Sessions(owner_inbox, limit, lambda: False, lambda thread: None)
    thread = asked(owner_inbox, "Fix it")
    finished(sessions)

    assert sessions.running is None
    assert sessions.paused() == until
    assert [request.thread for request in load_state(tmp_path / STATE_FILE).pending] == [thread]
    assert notes(owner_inbox, thread) == [WORKING_NOTE, PAUSED_NOTE.format(until=until)]
    assert errors == []


def test_a_note_for_a_dismissed_thread_is_dropped(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.note("gone", "🖥️ main · disk → ok")

    assert owner_inbox.threads.known == {}


class FakeBugsink(Bugsink):
    def __init__(self, issues: list[dict[str, Any]]) -> None:
        super().__init__(
            BugsinkSettings(url="https://bugs.example.com/api/canonical/0", team="team", server_projects=SERVER),
            "token",
        )
        self.issues = issues
        self.comments: list[tuple[str, str]] = []
        self.points: list[dict[str, Any]] = []
        self.resolve_status = 200
        self.resolved: list[str] = []

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.api, transport=httpx.MockTransport(self.resolving))

    def resolving(self, request: httpx.Request) -> httpx.Response:
        self.resolved.append(request.url.path)
        return httpx.Response(self.resolve_status, json={})

    async def watched(self) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        return [({"slug": "retro-speedlab-ops"}, issue) for issue in self.issues]

    async def newest_event(self, issue: str) -> dict[str, Any]:
        return {"data": {"level": "error"}, "stacktrace_md": "Disk almost full: The root disk of main is 91% full"}

    async def comment(self, issue: str, comment: str) -> None:
        self.comments.append((issue, comment))

    async def history(self, issue: str) -> list[dict[str, Any]]:
        return self.points


BUGSINK_ISSUE = {
    "id": "a1b2",
    "friendly_id": "RETRO-SPEEDLAB-OPS-3",
    "calculated_type": "Disk almost full",
    "calculated_value": "The root disk of main is 91% full",
    "digested_event_count": 4,
    "first_seen": "2026-11-24T08:00:00Z",
    "last_seen": "2026-11-24T08:03:00Z",
}
HEADLINE = "RETRO-SPEEDLAB-OPS-3 · error · Disk almost full: The root disk of main is 91% full"
SUMMARY = "The disk of main fills up (4 events)."


def summarised(issue: Issue) -> str:
    return f"The disk of main fills up ({issue.events} events)."


def board(tmp_path: Path, bugsink: FakeBugsink) -> tuple[Inbox, IssueBoard]:
    owner_inbox = inbox(tmp_path)
    issue_board = IssueBoard(bugsink, owner_inbox, summarised, tmp_path, SERVER)
    issue_board.state.since = "2026-11-24T00:00:00+00:00"
    return owner_inbox, issue_board


def card_thread(issue_board: IssueBoard, issue: str) -> str:
    return issue_board.shown[issue].thread


def point(number: int, kind: str, comment: str, author: str | None) -> dict[str, Any]:
    return {
        "id": number,
        "kind": kind,
        "comment": comment,
        "user_display_name": author,
        "timestamp": f"2026-11-24T08:1{number}:00Z",
    }


def test_a_new_bugsink_issue_gets_one_card_is_queued_pushed_and_its_summary_is_its_first_comment(
    tmp_path: Path,
) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    issue_board.poll()
    thread = card_thread(issue_board, "a1b2")

    assert owner_inbox.threads.known[thread].text == f"{HEADLINE}\n{SUMMARY}"
    assert owner_inbox.threads.known[thread].alert
    assert bugsink.comments == [("a1b2", f"Console · Maintainer: {SUMMARY}")]
    assert [request.thread for request in owner_inbox.state.pending] == [thread]
    assert pushes(owner_inbox) == [(thread, HEADLINE, f"RETRO-SPEEDLAB-OPS-3 · error · Disk almost full\n{SUMMARY}")]


def test_a_regressed_issue_says_so_in_its_thread(tmp_path: Path) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    bugsink.points = [point(1, "first_seen", "", None), point(2, "resolved", "", None), point(3, "regressed", "", None)]
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()

    assert REGRESSED_NOTE in notes(owner_inbox, card_thread(issue_board, "a1b2"))


def test_a_resolved_issue_loses_its_card_and_a_regression_gets_a_new_one(tmp_path: Path) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    first = card_thread(issue_board, "a1b2")
    bugsink.issues = []
    issue_board.poll()

    assert owner_inbox.state.pending == []
    assert owner_inbox.threads.known == {}
    assert load_board(tmp_path / ISSUES_FILE).shown == {}
    bugsink.issues = [BUGSINK_ISSUE]
    issue_board.poll()
    assert card_thread(issue_board, "a1b2") != first


CODE_ISSUE = {**BUGSINK_ISSUE, "id": "c3d4", "friendly_id": "RETRO-SPEEDLAB-12"}
RESOLVED_PATH = "/api/canonical/0/issues/c3d4/resolve/"
PASSED = "✅ The check passes now"


def checked(tmp_path: Path, bugsink: FakeBugsink, source: str, summary: str) -> tuple[Inbox, IssueBoard]:
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    thread = card_thread(issue_board, bugsink.issues[0]["id"])
    owner_inbox.state.pending = [Request(source, "check", thread, CHECK_AGAIN)]
    outcome = Outcome((), (), summary)
    finished(Sessions(owner_inbox, lambda request: outcome, lambda: False, issue_board.resolve))
    return owner_inbox, issue_board


def test_a_passed_owner_check_resolves_the_issue_and_closes_its_card(tmp_path: Path) -> None:
    bugsink = FakeBugsink([CODE_ISSUE])
    owner_inbox, issue_board = checked(tmp_path, bugsink, VERIFY, PASSED)

    assert bugsink.resolved == [RESOLVED_PATH]
    assert issue_board.shown == {}
    assert owner_inbox.threads.known == {}


@pytest.mark.parametrize(
    ("issue", "source", "summary"),
    [(CODE_ISSUE, VERIFY, "Still failing"), (CODE_ISSUE, ALERT, PASSED), (BUGSINK_ISSUE, VERIFY, PASSED)],
    ids=["check-failed", "fix-session", "ops-alert"],
)
def test_only_a_passed_owner_check_of_a_code_issue_resolves_it(
    tmp_path: Path, issue: dict[str, Any], source: str, summary: str
) -> None:
    bugsink = FakeBugsink([issue])
    _, issue_board = checked(tmp_path, bugsink, source, summary)

    assert bugsink.resolved == []
    assert list(issue_board.shown) == [issue["id"]]


def test_a_failed_resolve_keeps_the_card_and_says_so(tmp_path: Path) -> None:
    bugsink = FakeBugsink([CODE_ISSUE])
    bugsink.resolve_status = 503
    owner_inbox, issue_board = checked(tmp_path, bugsink, VERIFY, PASSED)

    said = notes(owner_inbox, card_thread(issue_board, "c3d4"))[-1]
    assert said.startswith("🧑 The check passed, but Bugsink did not resolve the issue")
    assert list(issue_board.shown) == ["c3d4"]


def test_the_issue_thread_is_mirrored_into_bugsink_comments_once(tmp_path: Path) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    thread = card_thread(issue_board, "a1b2")
    owner_inbox.threads.note(thread, "Looking into the disk.")
    owner_inbox.threads.said(thread, "Clean the Docker cache")
    owner_inbox.threads.note(thread, "Bugsink · Owner, 2026-11-24T08:07:00Z: Seen it")
    issue_board.poll()
    issue_board.poll()
    stamps = [note.at for note in owner_inbox.threads.known[thread].notes]

    assert bugsink.comments[1:] == [
        ("a1b2", f"Console · Maintainer, {stamps[0]}: Looking into the disk."),
        ("a1b2", f"Console · Owner, {stamps[1]}: Clean the Docker cache"),
    ]
    assert load_board(tmp_path / ISSUES_FILE).shown["a1b2"].mirrored == 3


def test_a_comment_written_in_bugsink_appears_once_in_the_issue_thread(tmp_path: Path) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    bugsink.points = [
        point(1, "first_seen", "", None),
        point(2, "manual_annotation", f"Console · Maintainer: {SUMMARY}", None),
        point(3, "manual_annotation", "Docker cleanup runs hourly now", "Owner"),
        point(4, "manual_annotation", "Resolved: its fix is merged", None),
    ]
    issue_board.poll()
    issue_board.poll()

    assert notes(owner_inbox, card_thread(issue_board, "a1b2")) == [
        "Bugsink · Owner, 2026-11-24T08:13:00Z: Docker cleanup runs hourly now",
        "Bugsink · the Bugsink API, 2026-11-24T08:14:00Z: Resolved: its fix is merged",
    ]
    assert json.loads((tmp_path / "relayed.json").read_text(encoding="utf-8")) == {"a1b2": 4}


def test_a_paused_or_limited_claude_gives_a_plain_summary(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    async def limited(prompt: str, options: ClaudeAgentOptions, minutes: int) -> str | None:
        raise UsageLimit(CLAUDE, datetime(2099, 1, 1, tzinfo=UTC))

    monkeypatch.setattr(summary, "work", limited)
    sessions = runner(inbox(tmp_path), None)
    issue = Issue(
        id="a1b2",
        short_id="RETRO-SPEEDLAB-OPS-3",
        project="retro-speedlab-ops",
        title="Disk almost full: full",
        events=4,
        first_seen="08:00",
        last_seen="08:03",
        level="error",
        trace="",
    )
    plain = "4 events in retro-speedlab-ops since 08:00, last at 08:03."

    assert Summaries(ClaudeAgentOptions(), sessions)(issue) == plain
    assert sessions.paused_until == datetime(2099, 1, 1, tzinfo=UTC)
    assert Summaries(ClaudeAgentOptions(), sessions)(issue) == plain


OTHER_ISSUE = {**BUGSINK_ISSUE, "id": "c3d4", "friendly_id": "RETRO-SPEEDLAB-OPS-4", "calculated_type": "Relay down"}


def test_older_open_issues_share_one_list_that_follows_bugsink_and_goes_when_empty(tmp_path: Path) -> None:
    bugsink = FakeBugsink([BUGSINK_ISSUE, OTHER_ISSUE])
    _, issue_board = board(tmp_path, bugsink)
    issue_board.state.since = "2026-11-24T09:00:00+00:00"
    heading = BACKLOG_HEADING.format(since="2026-11-24T09:00:00+00:00")
    issue_board.poll()

    assert (
        issue_board.backlog
        == f"{heading}\n- RETRO-SPEEDLAB-OPS-3: Disk almost full\n- RETRO-SPEEDLAB-OPS-4: Relay down"
    )
    bugsink.issues = [BUGSINK_ISSUE]
    issue_board.poll()
    assert issue_board.backlog == f"{heading}\n- RETRO-SPEEDLAB-OPS-3: Disk almost full"
    bugsink.issues = [{**BUGSINK_ISSUE, "last_seen": "2026-11-24T09:30:00Z"}]
    issue_board.poll()
    assert issue_board.backlog is None
    assert list(issue_board.shown) == ["a1b2"]


def test_the_board_pages_bugsink_at_most_every_two_minutes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    paged: list[int] = []
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    watched = bugsink.watched

    async def counted() -> list[tuple[dict[str, Any], dict[str, Any]]]:
        paged.append(1)
        return await watched()

    monkeypatch.setattr(bugsink, "watched", counted)
    monkeypatch.setattr(issues_module, "CHECK_EVERY", timedelta(minutes=2))
    _, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    issue_board.poll()

    assert len(paged) == 1
