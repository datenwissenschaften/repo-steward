import json
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from claude_agent_sdk import ClaudeAgentOptions
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward import drift, summary
from repo_steward.backend import Backend
from repo_steward.bugsink import Bugsink
from repo_steward.cli import still_open
from repo_steward.config import Config
from repo_steward.drift import Drift
from repo_steward.enablings import Enablings, digest_of
from repo_steward.escalations import KINDS, escalate_tool
from repo_steward.followups import Outcome
from repo_steward.inbox import Inbox
from repo_steward.issues import IssueBoard
from repo_steward.limits import UsageLimit
from repo_steward.notes import FIXED_NOTE, OPENED_NOTE, REGRESSED_NOTE, WORKING_NOTE
from repo_steward.owner import OwnerMessages
from repo_steward.sessions import Sessions
from repo_steward.state import OWNER_REQUEST
from repo_steward.summary import Summaries
from tests.fake_discord import CHANNEL, OWNER, STRANGER, FakeDiscord, snowflake, written
from tests.test_enablings import AFTER, BEFORE, COMMIT
from tests.test_ops import FakeSsh, called

scenarios("discord.feature")

PULL_REQUEST = "https://github.com/datenwissenschaften/retro-speedlab-suite/pull/41"
OTHER_PULL = "https://github.com/datenwissenschaften/retro-speedlab-suite/pull/42"
OLD = "1111111111111111111111111111111111111111"
WIDENED = '{"detail": "the table widens programs"}'
KOMPASS = "REMOTE-KOMPASS-2 · error · RuntimeError: No response returned.\nOne request got no response."
NOT_FIXED = "Kompass error not fixed: its code isn't in any repository I can reach."
MERGED_LINE = f"- [#41]({PULL_REQUEST}) the HUD clock is bigger"
WHAT = "The registrar wants a renewal payment."
STEP = "Pay the renewal at the registrar."
LAST_DIGEST = "1150000000000000001"
LOSSY = {
    "no JSON": "The digest, in short.",
    "without the pull request's link": json.dumps(
        {"Merged": ["Clock bigger"], "Fixed": ["Fixed"], "Decided": ["Seed hidden"], "Open": ["Route"]}
    ),
    "with a section less": json.dumps({"Merged": [f"[#41]({PULL_REQUEST}) Clock"], "Decided": ["Seed hidden"]}),
    "nothing": None,
}

Desk = dict[str, Any]


@pytest.fixture
def desk(tmp_path: Path, config: Config, monkeypatch: pytest.MonkeyPatch) -> Desk:
    found: Desk = {"folder": tmp_path, "config": config, "discord": FakeDiscord(), "answer": None, "asked": []}

    async def model(prompt: str, options: ClaudeAgentOptions, minutes: int) -> str | None:
        found["asked"].append(prompt)
        if isinstance(found["answer"], UsageLimit):
            raise found["answer"]
        answer: str | None = found["answer"]
        return answer

    monkeypatch.setattr(summary, "work", model)
    return found


def inbox_of(desk: Desk) -> Inbox:
    found: Inbox = desk["inbox"]
    return found


def discord_of(desk: Desk) -> FakeDiscord:
    found: FakeDiscord = desk["discord"]
    return found


def owner_of(desk: Desk) -> OwnerMessages:
    found: OwnerMessages = desk["owner"]
    return found


def wrote(desk: Desk, channel: str, author: str, text: str) -> str:
    discord = discord_of(desk)
    discord.next += 1
    message = str(discord.next)
    discord.messages[channel].append(written(message, author, text))
    return message


def answered(desk: Desk, outcome: Outcome) -> None:
    sessions = Sessions(inbox_of(desk), lambda request: outcome, lambda: False)
    sessions.step()
    assert sessions.running is not None
    sessions.running.exception()
    sessions.step()


@given("the steward reads the owner's channel")
def reads(desk: Desk) -> None:
    desk["inbox"] = discord_of(desk).inbox(desk["folder"], desk["config"], lambda text: None)
    desk["owner"] = OwnerMessages(desk["folder"], inbox_of(desk))
    owner_of(desk).poll()


@given(parsers.parse('the owner wrote "{text}" in the channel'))
@when(parsers.parse('the owner writes "{text}" in the channel'))
def owner_writes(desk: Desk, text: str) -> None:
    desk["message"] = wrote(desk, CHANNEL, OWNER, text)
    owner_of(desk).poll()


@when(parsers.parse('someone else writes "{text}" in the channel'))
def stranger_writes(desk: Desk, text: str) -> None:
    wrote(desk, CHANNEL, STRANGER, text)
    owner_of(desk).poll()


@given(parsers.parse('the session answers "{text}"'))
@when(parsers.parse('the session answers "{text}"'))
def session_answers(desk: Desk, text: str) -> None:
    answered(desk, Outcome((), (), text))


@then(parsers.parse('a thread named "{name}" starts on the owner\'s message'))
def thread_started(desk: Desk, name: str) -> None:
    assert discord_of(desk).threads == {desk["message"]: name}


@then(parsers.parse('the thread hears "{text}"'))
def thread_hears(desk: Desk, text: str) -> None:
    assert discord_of(desk).said(desk["message"]) == [WORKING_NOTE, text]


@then("no request waits")
def no_request(desk: Desk) -> None:
    assert inbox_of(desk).state.pending == []


@when(parsers.parse('the owner writes "{text}" in its thread'))
def owner_replies(desk: Desk, text: str) -> None:
    answered(desk, Outcome((), (), "✅ The HUD clock is bigger."))
    wrote(desk, desk["message"], OWNER, text)
    owner_of(desk).poll()


@then(parsers.parse('the next request carries the thread so far and "{text}"'))
def follow_up(desk: Desk, text: str) -> None:
    [request] = inbox_of(desk).state.pending
    assert request.source == OWNER_REQUEST
    assert "The HUD clock is too small" in request.text and "✅ The HUD clock is bigger." in request.text
    assert request.text.endswith(f"Owner: {text}")


@given(parsers.parse('the owner wrote "{text}" before the steward ever started'))
def before_start(desk: Desk, text: str) -> None:
    (desk["folder"] / "discord.json").unlink()
    wrote(desk, CHANNEL, OWNER, text)


@when("the steward starts for the first time")
def first_start(desk: Desk) -> None:
    desk["owner"] = OwnerMessages(desk["folder"], inbox_of(desk))
    owner_of(desk).poll()
    owner_of(desk).poll()


@given("the steward merged a pull request, fixed a Bugsink issue and decided a request today")
def a_day_of_work(desk: Desk) -> None:
    owner = inbox_of(desk)
    owner.digest.merged(PULL_REQUEST, "feat(hud)!: the HUD clock is bigger")
    owner.digest.add("RETRO-SPEEDLAB-BACKEND-7 · KeyError: 'game'", FIXED_NOTE)
    a_decision(desk)


@given("the steward decided a request today")
def a_decision(desk: Desk) -> None:
    owner = inbox_of(desk)
    owner_writes(desk, "Should the stream show the seed?")
    desk["decided"] = owner.state.pending[0].thread
    answered(desk, Outcome((), (), "🧑 The stream keeps the seed hidden.\nViewers asked to keep it a surprise."))


@given("a Bugsink issue's thread heard replayed comments, a session's steps and the session's answer today")
def replayed(desk: Desk) -> None:
    owner = inbox_of(desk)
    owner.pick_up("k2", KOMPASS, False)
    for note in (
        REGRESSED_NOTE,
        "Bugsink · the Bugsink API, 2026-12-12T17:13:58Z: Console · Maintainer: ✅ Remote-kompass dropped a request",
        WORKING_NOTE,
        "🖥️ mado · containers → ok",
        f"🧑 {NOT_FIXED}",
        "Bugsink · the Bugsink API, 2026-12-12T17:15:51Z: Console · Maintainer: 🖥️ main · containers → ok",
    ):
        owner.threads.note("k2", note)


@given("the summary model words every line shorter")
def model_words(desk: Desk) -> None:
    desk["answer"] = json.dumps({"Decided": ["The seed stays hidden."]})


@given(parsers.parse("the summary model answers {answer}"))
def model_answers(desk: Desk, answer: str) -> None:
    limited = UsageLimit("Claude", datetime(2099, 1, 1, tzinfo=UTC))
    desk["answer"] = limited if answer == "at its usage limit" else LOSSY[answer]


@given(parsers.parse("the steward decided {count:d} requests today"))
def many_decided(desk: Desk, count: int) -> None:
    for number in range(count):
        inbox_of(desk).digest.add(f"Request {number}", f"🧑 Decision {number} " + "x" * 60)


@given("a request waits")
def request_waits(desk: Desk) -> None:
    inbox_of(desk).request(wrote(desk, CHANNEL, OWNER, "Find a faster route"), "Find a faster route")


@given("a pull request of another request waits for its merge")
def pull_waits(desk: Desk) -> None:
    owner_writes(desk, "Make the timer bigger")
    desk["waiting"] = inbox_of(desk).state.pending[0].thread
    answered(desk, Outcome((OTHER_PULL,), (), "Made the timer bigger."))


@when("the owner's digest hour comes")
def digest_hour(desk: Desk) -> None:
    inbox = inbox_of(desk)
    inbox.digest.hour = 0
    discord_of(desk).posted.clear()
    sessions = Sessions(inbox, lambda request: None, lambda: False)
    words = Summaries(ClaudeAgentOptions(), sessions).worded
    if inbox.digest.poll(lambda: still_open(inbox, sessions, None, ZoneInfo("Africa/Johannesburg")), words):
        inbox.settle()
    inbox.digest.poll(lambda: [], words)


def fields_of(desk: Desk) -> dict[str, str]:
    [embed] = discord_of(desk).embeds(CHANNEL)
    return {field["name"]: field["value"] for field in embed["fields"]}


@then("one digest goes to the channel with Merged, Fixed, Decided and Open")
def one_digest(desk: Desk) -> None:
    [embed] = discord_of(desk).embeds(CHANNEL)
    desk["digest"] = json.dumps(embed, ensure_ascii=False)
    assert embed["title"].startswith("📋 Digest · ")
    assert fields_of(desk) == {
        "Merged": MERGED_LINE,
        "Fixed": "- RETRO-SPEEDLAB-BACKEND-7 KeyError: Bugsink resolved it",
        "Decided": "- Should the stream show the seed?: The stream keeps the seed hidden.",
        "Open": "- ⏳ Find a faster route",
    }


@then("it leaves out the steps on the way")
def no_steps(desk: Desk) -> None:
    assert WORKING_NOTE not in desk["digest"] and "Viewers asked" not in desk["digest"]


@then("it mentions nobody")
def silent(desk: Desk) -> None:
    [(_, body)] = discord_of(desk).posted
    assert body["allowed_mentions"] == {"parse": []} and "<@" not in json.dumps(body)


@then("it goes out once that day")
def once(desk: Desk) -> None:
    assert len(discord_of(desk).embeds(CHANNEL)) == 1


@then("the digest tells the issue in one line by its short id and the session's answer")
def one_line(desk: Desk) -> None:
    assert fields_of(desk)["Decided"] == f"- REMOTE-KOMPASS-2 RuntimeError: {NOT_FIXED}"


@then("the digest shows the model's words")
def model_shown(desk: Desk) -> None:
    assert fields_of(desk) == {"Decided": "- The seed stays hidden."}
    assert "Should the stream show the seed?: The stream keeps the seed hidden." in desk["asked"][0]


@then("the digest goes out in more than one message, every part under its section's name")
def in_parts(desk: Desk) -> None:
    embeds = discord_of(desk).embeds(CHANNEL)
    fields = [field for embed in embeds for field in embed["fields"]]
    assert len(embeds) > 1 and {field["name"] for field in fields} == {"Decided"}
    sizes = [
        len(embed["title"]) + sum(len(field["name"] + field["value"]) for field in embed["fields"]) for embed in embeds
    ]
    assert all(size <= 6000 for size in sizes) and all(len(embed["fields"]) <= 25 for embed in embeds)
    assert all(len(field["value"]) <= 1024 for field in fields)
    assert sum(field["value"].count("\n- ") + 1 for field in fields) == 120


@then("the decided request's thread goes and the waiting one stays")
def settled(desk: Desk) -> None:
    known = inbox_of(desk).threads.known
    assert desk["decided"] not in known and desk["waiting"] in known
    assert known[desk["waiting"]].notes[-1].text.startswith(OPENED_NOTE.format(url=OTHER_PULL))


@when(parsers.parse('a session escalates "{kind}"'))
def escalates(desk: Desk, kind: str) -> None:
    desk["mentions"] = []
    tool = escalate_tool(discord_of(desk).channel(desk["config"]), desk["mentions"].append)
    desk["answer"] = called(tool, {"kind": kind, "what": WHAT, "step": STEP})


@then("the mention is the kind and what happened, then the owner's one step")
def mention_layout(desk: Desk) -> None:
    [(_, body)] = discord_of(desk).posted
    assert body["content"] == f"<@{OWNER}> 💳 Money or account: {WHAT}\n👉 {STEP}"
    assert desk["mentions"] == [str(discord_of(desk).next)]


@given(parsers.parse('its session escalated "{kind}"'))
def session_escalated(desk: Desk, kind: str) -> None:
    thread = inbox_of(desk).state.pending[0].thread
    tool = escalate_tool(discord_of(desk).channel(desk["config"]), partial(inbox_of(desk).threads.mentioned, thread))
    called(tool, {"kind": kind, "what": WHAT, "step": STEP})
    desk["mention"] = str(discord_of(desk).next)


@then("the escalation is deleted")
def escalation_deleted(desk: Desk) -> None:
    assert discord_of(desk).deleted == [f"{CHANNEL}/messages/{desk['mention']}"]


@given("yesterday's digest is in the channel")
def last_digest(desk: Desk) -> None:
    inbox_of(desk).digest.day.messages = [LAST_DIGEST]


@then("yesterday's digest is deleted and the new one is kept")
def digest_replaced(desk: Desk) -> None:
    assert discord_of(desk).deleted == [f"{CHANNEL}/messages/{LAST_DIGEST}"]
    assert inbox_of(desk).digest.day.messages == [str(discord_of(desk).next)]


@given("the steward answered a command two days ago and another one just now")
def answered_commands(desk: Desk) -> None:
    inbox_of(desk).commands = lambda text: "▶️ Plans run."
    for at in (datetime.now(UTC) - timedelta(days=2), datetime.now(UTC)):
        discord_of(desk).next = snowflake(at)
        owner_writes(desk, "/plans run")
    desk["replies"] = list(inbox_of(desk).state.replies)


@then("the old answer is deleted and the new one stays")
def old_answer_deleted(desk: Desk) -> None:
    old, new = desk["replies"]
    assert discord_of(desk).deleted == [f"{CHANNEL}/messages/{old}"]
    assert inbox_of(desk).state.replies == [new]


@then("the owner is mentioned")
def mentioned(desk: Desk) -> None:
    [(channel, body)] = discord_of(desk).posted
    assert channel == CHANNEL and body["allowed_mentions"] == {"users": [OWNER]}
    assert body["content"].startswith(f"<@{OWNER}> ") and any(label in body["content"] for label in KINDS.values())


@then("the owner is not mentioned")
def not_mentioned(desk: Desk) -> None:
    assert discord_of(desk).posted == []
    assert "Decide anything else yourself" in desk["answer"]


class OneIssue(Bugsink):
    def __init__(self, config: Config, short_id: str) -> None:
        assert config.bugsink is not None
        super().__init__(config.bugsink, "bugsink-token")
        self.short_id = short_id
        self.resolved = False

    async def watched(self) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        if self.resolved:
            return []
        issue = {
            "id": self.short_id,
            "friendly_id": self.short_id,
            "calculated_type": "Disk",
            "calculated_value": "92% full",
            "digested_event_count": 3,
            "first_seen": "2099-01-01T00:00:00+00:00",
            "last_seen": "2099-01-01T00:00:00+00:00",
        }
        return [({"slug": "ops"}, issue)]

    async def newest_event(self, issue: str) -> dict[str, Any]:
        return {"data": {"level": "error"}, "stacktrace_md": "no frames"}

    async def comment(self, issue: str, text: str) -> None:
        return None

    async def history(self, issue: str) -> list[dict[str, Any]]:
        return []


def board(desk: Desk, short_id: str) -> IssueBoard:
    config: Config = desk["config"]
    assert config.bugsink is not None
    found = IssueBoard(
        OneIssue(config, short_id),
        inbox_of(desk),
        lambda issue: "92% of / is used.",
        desk["folder"] / short_id,
        config.bugsink.server_projects,
    )
    (desk["folder"] / short_id).mkdir()
    found.poll()
    return found


@when("a server alert opens in Bugsink")
def server_alert(desk: Desk) -> None:
    board(desk, "RETRO-SPEEDLAB-OPS-12")


@given("a server alert opened in Bugsink")
def alert_opened(desk: Desk) -> None:
    desk["board"] = board(desk, "RETRO-SPEEDLAB-OPS-12")
    [desk["outage"]] = discord_of(desk).threads


@given(parsers.parse('the owner wrote "{text}" in the outage\'s thread'))
def owner_in_outage(desk: Desk, text: str) -> None:
    wrote(desk, desk["outage"], OWNER, text)
    owner_of(desk).poll()


@given("someone else deleted the outage's message and its thread")
def outage_gone(desk: Desk) -> None:
    discord_of(desk).gone = {desk["outage"], f"{CHANNEL}/messages/{desk['outage']}"}


@when("Bugsink resolves it")
def resolves(desk: Desk) -> None:
    found: IssueBoard = desk["board"]
    assert isinstance(found.bugsink, OneIssue)
    found.bugsink.resolved = True
    found.poll()


@then("the outage's message and its thread are deleted")
def outage_deleted(desk: Desk) -> None:
    assert discord_of(desk).deleted == [f"{CHANNEL}/messages/{desk['outage']}", desk["outage"]]
    alert_gone(desk)


@given("the owner pinned the outage")
def outage_pinned(desk: Desk) -> None:
    discord_of(desk).pinned.add(desk["outage"])


@then("nothing is deleted")
def nothing_deleted(desk: Desk) -> None:
    assert discord_of(desk).deleted == []


@then("the alert's thread is gone")
def alert_gone(desk: Desk) -> None:
    found: IssueBoard = desk["board"]
    assert found.shown == {} and all(not kept.alert for kept in inbox_of(desk).threads.known.values())


@then("the channel shows the outage at once, with a thread for its work")
def outage_shown(desk: Desk) -> None:
    [outage] = discord_of(desk).said(CHANNEL)
    assert outage.startswith("🚨 RETRO-SPEEDLAB-OPS-12 · error · Disk: 92% full")
    [thread] = discord_of(desk).threads
    assert inbox_of(desk).threads.known[inbox_of(desk).state.pending[0].thread].discord == thread


@then("a code error opens without a message, for the digest")
def code_error(desk: Desk) -> None:
    discord_of(desk).posted.clear()
    board(desk, "RETRO-SPEEDLAB-BACKEND-9")
    assert discord_of(desk).posted == []
    assert [kept.discord for kept in inbox_of(desk).threads.known.values()].count(None) == 1


class SigningBackend(Backend):
    def __init__(self, refusal: str | None) -> None:
        super().__init__("https://api.example.com", "upload-key")
        self.refusal = refusal
        self.signed: list[str] = []

    def sign_table(self, commit: str) -> None:
        if self.refusal is not None:
            request = httpx.Request("POST", f"{self.api}/maintainer/ops-tables/{commit}")
            response = httpx.Response(httpx.codes.CONFLICT, text=self.refusal, request=request)
            raise httpx.HTTPStatusError("refused", request=request, response=response)
        self.signed.append(commit)


@given("a gate runs an older ops table than main")
def older_table(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    tables = {COMMIT: AFTER, OLD: BEFORE}
    monkeypatch.setattr(drift, "head_commit", lambda token, repository: COMMIT)
    monkeypatch.setattr(drift, "path_commits", lambda token, repository, path: [COMMIT, OLD])
    monkeypatch.setattr(drift, "file_at", lambda token, repository, path, ref: tables[ref])
    desk["backend"] = SigningBackend(None)


@given("the backend refuses the table because it widens the reach")
def refuses(desk: Desk) -> None:
    desk["backend"] = SigningBackend(WIDENED)


@when("a pull request merges")
def merges(desk: Desk) -> None:
    gate = f"{digest_of(BEFORE)}  /etc/ops-gate/verbs.toml\n"
    ops = FakeSsh(0, gate).ops()
    watch = Enablings(desk["folder"], ops, desk["backend"], lambda text: inbox_of(desk).notice(text))
    found = Drift("token", ("datenwissenschaften/retro-speedlab-suite", "deploy/ops/verbs.toml"), ops, watch)
    found.poll()
    found.soon()
    found.poll()
    desk["watch"] = watch


@then("the steward asks the backend to sign main's table")
def signed(desk: Desk) -> None:
    assert desk["backend"].signed == [COMMIT]
    assert desk["watch"].digests() == {digest_of(AFTER)}


@then("the digest tells which verbs are being enabled")
def enabling_told(desk: Desk) -> None:
    assert list(inbox_of(desk).digest.day.lines["Decided"].values()) == [
        "🖥️ Enabling uptime (`/usr/bin/uptime`) on main, home-lab: the backend signed the table of 0123456"
    ]


@then("the digest tells that the backend refused the table and why")
def refusal_told(desk: Desk) -> None:
    [line] = inbox_of(desk).digest.day.lines["Decided"].values()
    assert line.startswith("🖥️ The backend refused to sign the ops table of 0123456") and "widens programs" in line
    assert desk["watch"].digests() == set()
