import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from claude_agent_sdk import ClaudeAgentOptions

from repo_steward import discord, summary
from repo_steward import issues as issues_module
from repo_steward.bugsink import Bugsink
from repo_steward.config import Bugsink as BugsinkSettings
from repo_steward.discord import API_URL, Channel
from repo_steward.followups import AGAIN, TWICE, Outcome
from repo_steward.inbox import QUEUED, STATE_FILE, UNREADABLE, Inbox
from repo_steward.interface.components import COMPONENTS_V2, note
from repo_steward.interface.lifecycle import (
    OPENED_NOTE,
    OWNER_NOTE,
    PAUSED_NOTE,
    REGRESSED_NOTE,
    RETRY_NOTE,
    WORKING_NOTE,
)
from repo_steward.issues import BACKLOG_HEADING, ISSUES_FILE, Issue, IssueBoard, load_board
from repo_steward.limits import CLAUDE, UsageLimit
from repo_steward.sessions import RUN_FAILED, Sessions
from repo_steward.state import (
    ALERT,
    OWNER_REQUEST,
    VERIFY,
    Request,
    Thread,
    load_state,
    request_text,
    snowflake,
)
from repo_steward.state import posted as state_posted
from repo_steward.summary import Summaries
from repo_steward.threads import CHECK_AGAIN, FOLLOW_UP, history

SERVER = ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-")

CHANNEL = "900"
GUILD = "800"
BOT = {"id": "5", "bot": True}
OWNER = "42"
API = "/api/v10/channels"
MESSAGES = f"{API}/{CHANNEL}/messages"
PULL_REQUEST = "https://github.com/RetroSpeedLab/retro-speedlab-core/pull/7"
ANSWER = "300"
ALERT_TEXT = "RETRO-SPEEDLAB-OPS-8 · Stall\nNothing new"


def posted(message: str, author: str, content: str) -> dict[str, Any]:
    return {"id": message, "type": 0, "author": {"id": author}, "content": content, "embeds": []}


def posted_text(body: dict[str, Any]) -> str:
    return state_posted({"content": "", "embeds": [], **body})


def alert(message: str, content: str) -> dict[str, Any]:
    return {**posted(message, "5", content), "author": BOT}


def thread_messages(thread: str) -> str:
    return f"{API}/{thread}/messages"


def started(message: str, name: str) -> tuple[str, str, Any]:
    return ("POST", f"{MESSAGES}/{message}/threads", {"name": name, "auto_archive_duration": 1440})


def said(thread: str, text: str) -> tuple[str, str, Any]:
    return ("POST", thread_messages(thread), {**note(text), "allowed_mentions": {"parse": []}})


class FakeDiscord:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, messages: list[dict[str, Any]]) -> None:
        self.messages = messages
        self.threads: dict[str, list[dict[str, Any]]] = {}
        self.active: dict[str, str] = {}
        self.gone: set[str] = set()
        self.refused: set[str] = set()
        self.calls: list[tuple[str, str, Any]] = []
        monkeypatch.setattr(discord, "client", self.client)

    def read(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == "/api/v10/users/@me":
            return httpx.Response(200, json=BOT)
        if path == f"{API}/{CHANNEL}":
            return httpx.Response(200, json={"id": CHANNEL, "guild_id": GUILD})
        if path == f"/api/v10/guilds/{GUILD}/threads/active":
            threads = [{"id": key, "parent_id": CHANNEL, "last_message_id": last} for key, last in self.active.items()]
            return httpx.Response(200, json={"threads": threads})
        thread = path.split("/")[-2]
        found = self.messages if path == MESSAGES else self.threads.get(thread, [])
        after = int(request.url.params["after"]) if "after" in request.url.params else 0
        return httpx.Response(200, json=[message for message in found if int(message["id"]) > after])

    def respond(self, request: httpx.Request) -> httpx.Response:
        path = request.url.raw_path.decode().split("?")[0]
        body = json.loads(request.content) if request.content else None
        self.calls.append((request.method, path, body))
        if path in self.gone:
            return httpx.Response(404, json={})
        if path in self.refused:
            return httpx.Response(400, json={"code": 50035})
        if request.method == "GET":
            return self.read(request, path)
        if request.method == "DELETE":
            self.messages = [message for message in self.messages if f"{MESSAGES}/{message['id']}" != path]
        return httpx.Response(204 if request.method != "POST" else 200, json={"id": ANSWER})

    def client(self, token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(self.respond))

    def written(self) -> list[tuple[str, str, Any]]:
        return [call for call in self.calls if call[0] != "GET"]


def inbox(tmp_path: Path) -> Inbox:
    owner_inbox = Inbox(Channel("token", CHANNEL), OWNER, tmp_path, lambda text: None)
    owner_inbox.state.after = "100"
    return owner_inbox


def runner(owner_inbox: Inbox, outcome: Outcome | None) -> Sessions:
    return Sessions(owner_inbox, lambda request: outcome, lambda: False, lambda thread: None)


def finished(sessions: Sessions) -> None:
    sessions.step()
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()


def test_an_owner_message_gets_a_thread_and_is_queued(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix the stuck search\nIt hangs")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    owner_inbox.poll()

    assert fake.written() == [started("101", "Fix the stuck search")]
    assert [request.text for request in owner_inbox.state.pending] == ["Fix the stuck search\nIt hangs"]
    assert list(load_state(tmp_path / STATE_FILE).threads) == ["101"]


def test_bots_other_users_and_system_messages_are_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    system = {**posted("103", OWNER, ""), "type": 6}
    board = alert("104", f"🔀 PR · retro-speedlab-core#12\n{PULL_REQUEST}")
    fake = FakeDiscord(monkeypatch, [posted("101", "7", "Hi"), posted("102", "8", "Alert"), system, board])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()

    assert fake.written() == []
    assert owner_inbox.state.pending == []
    assert owner_inbox.state.after == "104"


def test_a_restart_resumes_after_the_last_seen_message(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    inbox(tmp_path).poll()
    restarted = Inbox(Channel("token", CHANNEL), OWNER, tmp_path, lambda text: None)
    restarted.poll()

    assert restarted.state.after == "101"
    assert [request.message for request in restarted.state.pending] == ["101"]
    assert len(fake.written()) == 1


def test_the_first_start_reads_only_new_messages(tmp_path: Path) -> None:
    moment = datetime(2026, 11, 18, tzinfo=UTC)

    assert int(snowflake(moment)) >> 22 == int(moment.timestamp() * 1000) - 1420070400000
    assert int(load_state(tmp_path / "missing.json").after) > int(snowflake(moment))


def test_a_finished_request_is_answered_and_its_pull_request_noted_without_reactions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    finished(runner(owner_inbox, Outcome(pull_requests=(PULL_REQUEST,), dropped=(), summary="Fixed the search.")))

    assert fake.written()[1:] == [
        said("101", WORKING_NOTE),
        said("101", f"{OPENED_NOTE.format(url=PULL_REQUEST)}\nFixed the search."),
    ]
    assert load_state(tmp_path / STATE_FILE).pending == []
    assert not [call for call in fake.calls if "/reactions" in call[1]]


def test_a_raising_request_is_retried_once_then_handed_to_the_owner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    error = RuntimeError("git clone failed")

    def broken(request: Request) -> Outcome | None:
        raise error

    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    sessions = Sessions(owner_inbox, broken, lambda: False, lambda thread: None)
    owner_inbox.poll()
    finished(sessions)
    reason = RUN_FAILED.format(error=error)

    assert said("101", RETRY_NOTE.format(reason=reason)) in fake.written()
    assert said("101", reason) not in fake.written()
    [request] = owner_inbox.state.pending
    assert request.text == "Fix it" + AGAIN.format(reason=reason)
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()
    assert fake.written()[-1] == said("101", OWNER_NOTE.format(reason=TWICE.format(reason=reason)))
    assert owner_inbox.state.pending == []


def test_a_result_is_one_short_note_and_a_done_result_needs_no_owner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    long = "Add `UPTIME_URL` to the vault. See the [report](/workspace/agent/reports/x.md).\n" + "- detail\n" * 60
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary=long)))
    owner_inbox.queue(Request(OWNER_REQUEST, "101", "101", "Check it"))
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="✅ The secrets sync is green again.")))

    assert [posted_text(body) for _, path, body in fake.written() if path == thread_messages("101")] == [
        WORKING_NOTE,
        OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault. See the report.\n- detail"),
        WORKING_NOTE,
        "✅ The secrets sync is green again.",
    ]


def test_a_request_behind_another_is_told_in_its_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "First"), posted("102", OWNER, "Second")])
    inbox(tmp_path).poll()

    assert [call for call in fake.written() if call[1].endswith("/messages")] == [said("102", QUEUED)]


def test_a_busy_maintainer_tells_the_request_once_and_announces_its_work_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, None)
    owner_inbox.poll()
    finished(sessions)
    finished(sessions)

    assert [call for call in fake.written() if call[1].endswith("/messages")] == [
        said("101", WORKING_NOTE),
        said("101", QUEUED),
    ]
    assert [request.message for request in owner_inbox.state.pending] == ["101"]


def test_an_unreadable_message_is_rejected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()

    [(method, path, body)] = fake.written()
    assert (method, path, posted_text(body)) == ("POST", MESSAGES, UNREADABLE)
    assert owner_inbox.state.pending == []


def test_a_reply_to_a_bot_post_carries_the_post() -> None:
    board = {
        "content": "",
        "embeds": [{"title": "Search stuck", "description": "No pieces for 3 h", "url": "https://x"}],
    }
    reply = {**posted("101", OWNER, "Look into this"), "type": 19, "referenced_message": board}

    assert request_text(reply) == (
        "Look into this\n\nIn reply to this Discord post:\nSearch stuck\nNo pieces for 3 h\nhttps://x"
    )


def test_an_alert_is_taken_once_and_a_run_without_a_change_hands_it_to_the_owner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    issue = {**alert("202", ""), "embeds": [{"title": "RETRO-SPEEDLAB-BACKEND-3 · KeyError: host"}]}
    fake = FakeDiscord(monkeypatch, [alert("200", ALERT_TEXT), issue])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    owner_inbox.poll()
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Nothing to fix. The disk is fine.")))

    assert fake.written()[:4] == [
        started("200", "RETRO-SPEEDLAB-OPS-8 · Stall"),
        started("202", "RETRO-SPEEDLAB-BACKEND-3 · KeyError: host"),
        said("200", WORKING_NOTE),
        said("200", OWNER_NOTE.format(reason="Nothing to fix. The disk is fine.")),
    ]
    assert [request.message for request in load_state(tmp_path / STATE_FILE).pending] == ["202"]


def test_a_dropped_commit_is_queued_again_once(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [alert("200", ALERT_TEXT)])
    owner_inbox = inbox(tmp_path)
    dropped = "No pull request for retro-speedlab-core: `uv run pytest -q` failed in the final checks"
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(dropped,), summary="Fixed the stall."))
    owner_inbox.poll()
    finished(sessions)

    assert said("200", RETRY_NOTE.format(reason=dropped)) in fake.written()
    [request] = owner_inbox.state.pending
    assert request.text.endswith(AGAIN.format(reason=dropped))


def test_an_alert_with_a_fix_keeps_its_post_until_bugsink_resolves_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [alert("200", ALERT_TEXT)])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    finished(runner(owner_inbox, Outcome(pull_requests=(PULL_REQUEST,), dropped=(), summary="Fixed the stall.")))

    assert said("200", f"{OPENED_NOTE.format(url=PULL_REQUEST)}\nFixed the stall.") in fake.written()
    assert ("DELETE", f"{MESSAGES}/200", None) not in fake.written()
    assert list(load_state(tmp_path / STATE_FILE).threads) == ["200"]


def test_a_closed_alert_loses_its_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("150", "7", "Earlier"), alert("200", ALERT_TEXT)])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    finished(runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Looked into it.")))
    fake.messages = fake.messages[:1]
    owner_inbox.poll()

    assert fake.written()[-1] == ("DELETE", f"{API}/200", None)
    assert owner_inbox.state.threads == {}


def test_an_owner_reply_in_a_thread_continues_its_session(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Found the cause."))
    owner_inbox.poll()
    finished(sessions)
    fake.threads["101"] = [alert("110", "Found the cause."), posted("111", OWNER, "Now fix it")]
    fake.active = {"101": "111", "999": "998"}
    owner_inbox.poll()
    owner_inbox.poll()
    [request] = owner_inbox.state.pending

    assert (request.message, request.thread) == ("111", "101")
    assert request.text == FOLLOW_UP + "Fix it\n\nThe thread so far, oldest first:\n" + (
        "Maintainer: Found the cause.\n\nOwner: Now fix it"
    )
    finished(sessions)
    assert fake.written()[-2:] == [
        said("101", WORKING_NOTE),
        said("101", OWNER_NOTE.format(reason="Found the cause.")),
    ]
    assert [call for call in fake.written() if call[0] == "POST" and "/threads" in call[1]] == [
        started("101", "Fix it")
    ]


def test_a_dismissed_message_goes_with_its_thread_and_its_request(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Fix it")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()
    owner_inbox.dismiss("101")

    assert fake.written()[1:] == [("DELETE", f"{MESSAGES}/101", None), ("DELETE", f"{API}/101", None)]
    assert load_state(tmp_path / STATE_FILE).pending == []
    assert load_state(tmp_path / STATE_FILE).threads == {}


def test_a_dismissed_running_alert_posts_no_answer(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [alert("200", "RETRO-SPEEDLAB-OPS-8 · Stall")])
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, Outcome(pull_requests=(), dropped=(), summary="Fixed the stall."))
    owner_inbox.poll()
    sessions.step()
    owner_inbox.dismiss("200")
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()

    assert fake.written()[1:] == [
        said("200", WORKING_NOTE),
        ("DELETE", f"{MESSAGES}/200", None),
        ("DELETE", f"{API}/200", None),
    ]
    assert owner_inbox.state.pending == []


def test_work_on_it_now_moves_the_item_ahead_of_the_waiting_ones_and_keeps_a_pause(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeDiscord(monkeypatch, [posted("101", OWNER, "A"), posted("102", OWNER, "B"), posted("103", OWNER, "C")])
    owner_inbox = inbox(tmp_path)
    sessions = runner(owner_inbox, None)
    owner_inbox.poll()
    sessions.running = sessions.executor.submit(lambda: None)
    sessions.paused_until = datetime(2099, 1, 1, tzinfo=UTC)
    sessions.prefer("103")

    assert [request.thread for request in load_state(tmp_path / STATE_FILE).pending] == ["101", "103", "102"]
    assert sessions.paused() == datetime(2099, 1, 1, tzinfo=UTC)


def test_a_usage_limit_keeps_the_request_and_pauses_without_a_report(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    until = datetime(2099, 1, 1, tzinfo=UTC)

    def limit(request: Request) -> Outcome | None:
        raise UsageLimit(CLAUDE, until)

    errors: list[str] = []
    monkeypatch.setattr("repo_steward.sessions.logger.error", errors.append)
    fake = FakeDiscord(monkeypatch, [alert("200", ALERT_TEXT)])
    owner_inbox = inbox(tmp_path)
    sessions = Sessions(owner_inbox, limit, lambda: False, lambda thread: None)
    owner_inbox.poll()
    finished(sessions)

    assert sessions.running is None
    assert sessions.paused() == until
    assert [request.message for request in load_state(tmp_path / STATE_FILE).pending] == ["200"]
    assert fake.written() == [
        started("200", "RETRO-SPEEDLAB-OPS-8 · Stall"),
        said("200", WORKING_NOTE),
        said("200", PAUSED_NOTE.format(until=until)),
    ]
    assert errors == []


def test_a_thread_that_already_exists_is_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"code": 160004})

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(refused))

    monkeypatch.setattr(discord, "client", client)

    Channel("token", CHANNEL).thread("101", "Fix it")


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


def summarised(issue: Issue) -> str:
    return f"The disk of main fills up ({issue.events} events)."


def board(tmp_path: Path, bugsink: FakeBugsink) -> tuple[Inbox, IssueBoard]:
    owner_inbox = inbox(tmp_path)
    issue_board = IssueBoard(bugsink, owner_inbox, summarised, tmp_path, SERVER)
    issue_board.state.since = "2026-11-24T00:00:00+00:00"
    return owner_inbox, issue_board


def point(number: int, kind: str, comment: str, author: str | None) -> dict[str, Any]:
    return {
        "id": number,
        "kind": kind,
        "comment": comment,
        "user_display_name": author,
        "timestamp": f"2026-11-24T08:1{number}:00Z",
    }


def test_a_new_bugsink_issue_is_posted_once_queued_and_its_summary_is_its_first_comment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    issue_board.poll()

    [(method, path, body), thread] = fake.written()
    [container] = body["components"]
    assert (method, path, thread) == ("POST", MESSAGES, started(ANSWER, HEADLINE))
    assert posted_text(body) == f"{HEADLINE}\n-# 🔧 Working on it · queued\nThe disk of main fills up (4 events)."
    assert [button["label"] for button in container["components"][-1]["components"]] == ["Work on it now", "Dismiss"]
    assert bugsink.comments == [("a1b2", "Discord · Maintainer: The disk of main fills up (4 events).")]
    assert [request.thread for request in owner_inbox.state.pending] == [ANSWER]
    fake.messages = [{**alert(ANSWER, ""), **body}]
    owner_inbox.poll()
    assert len(fake.written()) == 2


def test_a_regressed_issue_says_so_in_its_thread(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    bugsink.points = [point(1, "first_seen", "", None), point(2, "resolved", "", None), point(3, "regressed", "", None)]
    _, issue_board = board(tmp_path, bugsink)
    issue_board.poll()

    assert said(ANSWER, REGRESSED_NOTE) in fake.written()


def test_a_resolved_issue_loses_its_post_and_thread_and_a_regression_is_posted_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    fake.messages = [card_post(ANSWER, "RETRO-SPEEDLAB-OPS-3 · Disk almost full")]
    bugsink.issues = []
    issue_board.poll()

    assert fake.written()[-2:] == [("DELETE", f"{MESSAGES}/{ANSWER}", None), ("DELETE", f"{API}/{ANSWER}", None)]
    assert owner_inbox.state.pending == []
    assert load_board(tmp_path / ISSUES_FILE).shown == {}
    bugsink.issues = [BUGSINK_ISSUE]
    issue_board.poll()
    assert [call[:2] for call in fake.written()[-2:]] == [("POST", MESSAGES), ("POST", f"{MESSAGES}/{ANSWER}/threads")]


CODE_ISSUE = {**BUGSINK_ISSUE, "id": "c3d4", "friendly_id": "RETRO-SPEEDLAB-12"}
RESOLVED_PATH = "/api/canonical/0/issues/c3d4/resolve/"
PASSED = "✅ The check passes now"


def checked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bugsink: FakeBugsink, source: str, summary: str
) -> tuple[FakeDiscord, IssueBoard]:
    fake = FakeDiscord(monkeypatch, [])
    owner_inbox, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    owner_inbox.state.pending = [Request(source, ANSWER, ANSWER, CHECK_AGAIN)]
    outcome = Outcome((), (), summary)
    finished(Sessions(owner_inbox, lambda request: outcome, lambda: False, issue_board.resolve))
    return fake, issue_board


def test_a_passed_owner_check_resolves_the_issue_and_closes_its_card(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bugsink = FakeBugsink([CODE_ISSUE])
    fake, issue_board = checked(monkeypatch, tmp_path, bugsink, VERIFY, PASSED)

    assert bugsink.resolved == [RESOLVED_PATH]
    assert issue_board.shown == {}
    assert fake.written()[-3:] == [
        said(ANSWER, PASSED),
        ("DELETE", f"{MESSAGES}/{ANSWER}", None),
        ("DELETE", f"{API}/{ANSWER}", None),
    ]


@pytest.mark.parametrize(
    ("issue", "source", "summary"),
    [(CODE_ISSUE, VERIFY, "Still failing"), (CODE_ISSUE, ALERT, PASSED), (BUGSINK_ISSUE, VERIFY, PASSED)],
    ids=["check-failed", "fix-session", "ops-alert"],
)
def test_only_a_passed_owner_check_of_a_code_issue_resolves_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, issue: dict[str, Any], source: str, summary: str
) -> None:
    bugsink = FakeBugsink([issue])
    _, issue_board = checked(monkeypatch, tmp_path, bugsink, source, summary)

    assert bugsink.resolved == []
    assert list(issue_board.shown) == [issue["id"]]


def test_a_failed_resolve_keeps_the_card_and_says_so(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bugsink = FakeBugsink([CODE_ISSUE])
    bugsink.resolve_status = 503
    fake, issue_board = checked(monkeypatch, tmp_path, bugsink, VERIFY, PASSED)

    [(method, path, body)] = fake.written()[-1:]
    assert (method, path) == ("POST", thread_messages(ANSWER))
    assert posted_text(body).startswith("🧑 Needs the owner: the check passed, but Bugsink did not resolve the issue")
    assert list(issue_board.shown) == ["c3d4"]


def test_the_issue_thread_is_mirrored_into_bugsink_comments_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    _, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    fake.threads[ANSWER] = [
        {**alert("301", "Looking into the disk."), "timestamp": "2026-11-24T08:05:00Z"},
        {**posted("302", OWNER, "Clean the Docker cache"), "timestamp": "2026-11-24T08:06:00Z"},
        {**posted("303", OWNER, ""), "type": 18, "timestamp": "2026-11-24T08:06:30Z"},
        {**alert("304", "Bugsink · Owner, 2026-11-24T08:07:00Z: Seen it"), "timestamp": "2026-11-24T08:07:00Z"},
    ]
    fake.active = {ANSWER: "304"}
    issue_board.poll()
    issue_board.poll()

    assert bugsink.comments[1:] == [
        ("a1b2", "Discord · Maintainer, 2026-11-24T08:05:00Z: Looking into the disk."),
        ("a1b2", "Discord · Owner, 2026-11-24T08:06:00Z: Clean the Docker cache"),
    ]
    assert load_board(tmp_path / ISSUES_FILE).shown["a1b2"].mirrored == "304"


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


def test_older_open_issues_share_one_list_that_follows_bugsink_and_goes_when_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE, OTHER_ISSUE])
    _, issue_board = board(tmp_path, bugsink)
    issue_board.state.since = "2026-11-24T09:00:00+00:00"
    heading = BACKLOG_HEADING.format(since="2026-11-24T09:00:00+00:00")
    issue_board.poll()

    [(method, path, body)] = fake.written()
    assert (method, path) == ("POST", MESSAGES)
    assert (
        posted_text(body) == f"{heading}\n- RETRO-SPEEDLAB-OPS-3: Disk almost full\n- RETRO-SPEEDLAB-OPS-4: Relay down"
    )
    fake.messages = [{**alert("310", ""), **body}]
    issue_board.poll()
    assert len(fake.written()) == 1
    bugsink.issues = [BUGSINK_ISSUE]
    issue_board.poll()
    assert fake.written()[-1][:2] == ("PATCH", f"{MESSAGES}/310")
    assert posted_text(fake.written()[-1][2]) == f"{heading}\n- RETRO-SPEEDLAB-OPS-3: Disk almost full"
    bugsink.issues = [{**BUGSINK_ISSUE, "last_seen": "2026-11-24T09:30:00Z"}]
    issue_board.poll()
    assert fake.written()[-1] == ("DELETE", f"{MESSAGES}/310", None)
    [*_, shown] = [call for call in fake.written() if call[:2] == ("POST", MESSAGES)]
    assert posted_text(shown[2]).startswith("RETRO-SPEEDLAB-OPS-3 · error · ")


def test_a_missing_list_is_posted_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [])
    _, issue_board = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    issue_board.state.since = "2026-11-24T09:00:00+00:00"
    issue_board.poll()
    issue_board.poll()

    assert [call[:2] for call in fake.written()] == [("POST", MESSAGES), ("POST", MESSAGES)]


def test_a_thread_created_notice_in_the_channel_is_deleted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [{**alert("150", ""), "type": 18}])
    inbox(tmp_path).poll()

    assert fake.written() == [("DELETE", f"{MESSAGES}/150", None)]


def card_post(message: str, content: str) -> dict[str, Any]:
    return {**alert(message, content), "flags": COMPONENTS_V2}


def test_an_older_plain_post_is_replaced_by_a_card(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [alert("400", "RETRO-SPEEDLAB-OPS-3 · Disk almost full")])
    _, issue_board = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    issue_board.poll()

    assert fake.written()[0][:2] == ("POST", MESSAGES)
    assert ("DELETE", f"{MESSAGES}/400", None) in fake.written()
    assert load_board(tmp_path / ISSUES_FILE).shown["a1b2"].message == ANSWER


def test_a_reset_board_keeps_the_post_already_in_the_channel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [card_post("400", "RETRO-SPEEDLAB-OPS-3 · error · Disk almost full")])
    _, issue_board = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    issue_board.poll()
    issue_board.poll()

    assert [call for call in fake.written() if call[0] == "POST"] == []
    assert load_board(tmp_path / ISSUES_FILE).shown["a1b2"].message == "400"


def test_stale_copies_and_posts_of_resolved_issues_go_with_their_threads_and_requests(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    older = alert("400", "RETRO-SPEEDLAB-OPS-3 · Disk almost full")
    resolved = alert("450", "RETRO-SPEEDLAB-OPS-9 · CI failing on main")
    newer = card_post("500", "RETRO-SPEEDLAB-OPS-3 · error · Disk almost full")
    fake = FakeDiscord(monkeypatch, [older, resolved, newer])
    owner_inbox, issue_board = board(tmp_path, FakeBugsink([BUGSINK_ISSUE]))
    owner_inbox.poll()
    issue_board.poll()

    deleted = [call[1] for call in fake.written() if call[0] == "DELETE"]
    assert deleted == [f"{MESSAGES}/400", f"{API}/400", f"{MESSAGES}/450", f"{API}/450"]
    assert [request.message for request in owner_inbox.state.pending] == ["500"]
    assert load_board(tmp_path / ISSUES_FILE).shown["a1b2"].message == "500"


def test_a_comment_written_in_bugsink_appears_once_in_the_issue_thread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [])
    bugsink = FakeBugsink([BUGSINK_ISSUE])
    _, issue_board = board(tmp_path, bugsink)
    issue_board.poll()
    bugsink.points = [
        point(1, "first_seen", "", None),
        point(2, "manual_annotation", "Discord · Maintainer: The disk of main fills up (4 events).", None),
        point(3, "manual_annotation", "Docker cleanup runs hourly now", "Owner"),
        point(4, "manual_annotation", "Resolved: its fix is merged", None),
    ]
    issue_board.poll()
    issue_board.poll()

    assert [call for call in fake.written() if call[1] == thread_messages(ANSWER)] == [
        said(ANSWER, "Bugsink · Owner, 2026-11-24T08:13:00Z: Docker cleanup runs hourly now"),
        said(ANSWER, "Bugsink · the Bugsink API, 2026-11-24T08:14:00Z: Resolved: its fix is merged"),
    ]
    assert json.loads((tmp_path / "relayed.json").read_text(encoding="utf-8")) == {"a1b2": 4}


def test_an_alert_card_another_bot_posts_is_no_issue_and_its_words_are_not_the_maintainers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    impostor = {**alert("210", ALERT_TEXT), "author": {"id": "6", "bot": True}}
    FakeDiscord(monkeypatch, [impostor])
    owner_inbox = inbox(tmp_path)
    owner_inbox.poll()

    assert owner_inbox.threads.known == {}
    thread = Thread(alert=False, text="Fix the HUD", cursor="0")
    told = history("", thread, [posted("1", OWNER, "Go"), alert("2", "Done"), impostor], OWNER, "5")
    assert "Owner: Go" in told and "Maintainer: Done" in told
    assert "Someone else: RETRO-SPEEDLAB-OPS-8" in told and "Maintainer: RETRO" not in told


def test_the_board_pages_bugsink_at_most_every_two_minutes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeDiscord(monkeypatch, [])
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


def test_an_owner_thread_whose_post_is_gone_is_forgotten_like_an_alert(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeDiscord(monkeypatch, [posted("150", OWNER, "Kept"), posted("160", OWNER, "Newer")])
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.open("155", "Deleted by the owner", False)
    owner_inbox.poll()

    assert "155" not in owner_inbox.threads.known
