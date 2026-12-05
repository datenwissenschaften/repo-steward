import asyncio
import threading
import time
from concurrent.futures import Future
from datetime import timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward.console.a2ui import LABEL
from repo_steward.console.actions import Actions
from repo_steward.console.display import NEEDS, Display
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.console.workbench import Workbench
from repo_steward.followups import Outcome
from repo_steward.inbox import Inbox
from repo_steward.interviews import OVER, Interviews, interview_tool
from repo_steward.loop import Loop
from repo_steward.proposals import Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import OWNER_REQUEST, Request

scenarios("interviews.feature")

THREAD = "a1b2c3d4"
DATABASE = {
    "question": "Which database keeps the leaderboard?",
    "header": "Database",
    "options": [
        {"label": "SQLite", "description": "One file beside the app, nothing to run."},
        {"label": "Postgres", "description": "A server of its own, ready for many writers."},
    ],
}
SCHEDULE = {
    "question": "How often does the leaderboard reset?",
    "header": "Reset",
    "options": [
        {"label": "Daily", "description": "A fresh race every day."},
        {"label": "Never", "description": "One board for all time."},
    ],
}
WAIT_SECONDS = 10.0
SHORT_WAIT_SECONDS = 0.3
POLL_SECONDS = 0.01

Components = dict[str, dict[str, Any]]


@pytest.fixture
def world(tmp_path: Path) -> dict[str, Any]:
    pushes: list[tuple[str, str, str]] = []
    loop, display = Loop(), Display()
    inbox = Inbox(tmp_path, lambda text: None, lambda *pushed: pushes.append(pushed))
    sessions = Sessions(inbox, lambda request: Outcome((), (), "done"), lambda: False, lambda thread: None)
    interviews = Interviews(loop.call, inbox.threads, timedelta(seconds=WAIT_SECONDS))
    proposals = Proposals(tmp_path / "proposals")
    shortcuts = Shortcuts((), httpx.HTTPTransport())
    where = ("token", "https://api.example.com")
    zone = ZoneInfo("Africa/Johannesburg")
    workbench = Workbench(inbox, sessions, None, proposals, display, where, shortcuts, zone, interviews)
    actions = Actions(workbench, proposals, (print, print))
    return {
        "loop": loop,
        "display": display,
        "inbox": inbox,
        "sessions": sessions,
        "interviews": interviews,
        "workbench": workbench,
        "actions": actions,
        "pushes": pushes,
        "heard": [],
    }


@given(parsers.parse('a session works on the thread "{title}"'))
def working(world: dict[str, Any], title: str) -> None:
    world["inbox"].threads.open(THREAD, title, False, False)
    world["inbox"].queue(Request(OWNER_REQUEST, "m1", THREAD, title))
    world["sessions"].running, world["sessions"].current = Future(), world["inbox"].state.pending[0]


@given("the session waits only a moment for answers")
def briefly(world: dict[str, Any]) -> None:
    world["interviews"].wait = timedelta(seconds=SHORT_WAIT_SECONDS)


def asks(world: dict[str, Any], questions: list[dict[str, Any]]) -> None:
    tool = interview_tool(world["interviews"], THREAD)

    async def asked() -> dict[str, Any]:
        return await tool.handler({"questions": questions})

    def session() -> None:
        world["heard"].append(asyncio.run(asked()))

    world["session"] = threading.Thread(target=session)
    world["session"].start()
    while world["interviews"].open_in(THREAD) is None and world["session"].is_alive():
        time.sleep(POLL_SECONDS)
    world["loop"].react(0)
    world["workbench"].poll()


def heard(world: dict[str, Any]) -> str:
    world["session"].join()
    [answer] = world["heard"]
    return str(answer["content"][0]["text"])


def card(world: dict[str, Any]) -> Components:
    [found] = [shown for shown in world["display"].screen.board.surfaces if shown.id == f"item-{THREAD}"]
    return {component["id"]: component for component in found.components}


def picks(world: dict[str, Any], question: int, answer: str) -> None:
    interview = world["interviews"].open_in(THREAD)
    context = {"interview": interview.id, "question": question, "answer": answer}
    world["actions"].handle(world["display"], "answer", context)


@when(parsers.parse('the session asks "{question}" with SQLite first and Postgres'))
def asks_database(world: dict[str, Any], question: str) -> None:
    asks(world, [{**DATABASE, "question": question}])


@when("the session asks two questions")
def asks_two(world: dict[str, Any]) -> None:
    asks(world, [DATABASE, SCHEDULE])


@when("the session asks a question with only one option")
def asks_one_option(world: dict[str, Any]) -> None:
    asks(world, [{**DATABASE, "options": DATABASE["options"][:1]}])


@when(parsers.parse('the owner picks "{answer}"'))
def owner_picks(world: dict[str, Any], answer: str) -> None:
    interview = world["interviews"].open_in(THREAD)
    [question] = [
        index for index, asked in enumerate(interview.questions) if answer in [o.label for o in asked.options]
    ]
    picks(world, question, answer)


@when(parsers.parse('the owner answers "{answer}" under Other'))
def owner_other(world: dict[str, Any], answer: str) -> None:
    picks(world, 0, answer)


@when("the owner does not answer in time")
def no_answer(world: dict[str, Any]) -> None:
    world["session"].join()
    world["loop"].react(0)
    world["workbench"].poll()


@then("the thread needs the owner and shows the question with SQLite first, each with its description")
def shown(world: dict[str, Any]) -> None:
    [entry] = [entry for entry in world["display"].screen.board.entries if entry.surface == f"item-{THREAD}"]
    shown = card(world)
    assert entry.section == NEEDS
    assert shown["q0"]["text"] == "**Which database keeps the leaderboard?**"
    assert shown["q0_options"]["children"] == ["q0_o0", "q0_o1"]
    assert shown["q0_o0_label"]["text"] == "**SQLite**"
    assert shown["q0_o0_about"]["text"] == "One file beside the app, nothing to run."
    assert shown["q0_o0"]["action"]["event"]["context"] == {
        "interview": world["interviews"].open_in(THREAD).id,
        "question": 0,
        "answer": "SQLite",
    }
    assert shown["q0_other"]["component"] == "TextField"
    assert shown["q0_send"]["action"]["event"]["context"]["answer"] == {"@path": "/other/0"}


@then("the thread view asks the question once, in the card that takes the answer")
def asked_once(world: dict[str, Any]) -> None:
    shown = world["display"].screen.threads[THREAD].surfaces
    asking = [
        surface.id
        for surface in shown
        for component in surface.components
        if "Which database keeps the leaderboard?" in str(component.get("text", ""))
    ]
    assert asking == [f"thread-{THREAD}"]


@then("the side list names the question as the thread's headline")
def listed_question(world: dict[str, Any]) -> None:
    [listed] = [listed for listed in world["display"].screen.listed if listed.thread == THREAD]
    assert listed.headline == "🧑 Which database keeps the leaderboard?"


@then(parsers.parse('the owner\'s phone gets a push that asks "{question}"'))
def pushed(world: dict[str, Any], question: str) -> None:
    assert world["pushes"] == [(THREAD, "Keep the leaderboard", f"🧑 {question}")]


@then(parsers.parse('the session hears "{answer}" in the same run'))
def hears(world: dict[str, Any], answer: str) -> None:
    assert heard(world) == f"The owner answered:\n- Which database keeps the leaderboard? {answer}"


@then(parsers.parse('the session hears "{first}" and "{second}" in the same run'))
def hears_both(world: dict[str, Any], first: str, second: str) -> None:
    assert heard(world) == (
        f"The owner answered:\n- Which database keeps the leaderboard? {first}\n"
        f"- How often does the leaderboard reset? {second}"
    )


@then("the thread keeps the question and the owner's answer")
def kept(world: dict[str, Any]) -> None:
    notes = [(note.author, note.text) for note in world["inbox"].threads.known[THREAD].notes]
    assert ("Maintainer", "🧑 Which database keeps the leaderboard?") in notes
    assert notes[-1] == ("Owner", "Which database keeps the leaderboard? SQLite")


@then("the interview leaves the thread")
def left(world: dict[str, Any]) -> None:
    world["workbench"].poll()
    assert world["interviews"].open_in(THREAD) is None and "q0" not in card(world)


@then("the session still waits and the picked option is marked")
def still_waits(world: dict[str, Any]) -> None:
    assert world["session"].is_alive()
    shown = card(world)
    assert (shown["q0_o0"]["variant"], shown["q0_o1"]["variant"]) == ("primary", "default")
    assert shown[LABEL.format(id="q1_o0")]["text"] == "**Daily**"


@then(parsers.parse("the session hears to go on with its recommendation {label}"))
def recommendation(world: dict[str, Any], label: str) -> None:
    assert heard(world) == (
        "The owner did not answer in time. Go on with your recommendation and say so in your answer:\n"
        f"- Which database keeps the leaderboard? {label}"
    )


@then("the thread says the session went on with its recommendation")
def said_recommendation(world: dict[str, Any]) -> None:
    assert world["inbox"].threads.known[THREAD].notes[-1].text == "⏱️ No answer in time: going on with SQLite."


@then("a late answer is told the interview is over")
def late(world: dict[str, Any]) -> None:
    told: list[str] = []
    world["display"].tell = told.append
    world["actions"].handle(world["display"], "answer", {"interview": "gone", "question": 0, "answer": "SQLite"})
    assert told == [OVER]


@then("the tool refuses it, naming the rule, and the thread shows no interview")
def refused(world: dict[str, Any]) -> None:
    world["session"].join()
    [answer] = world["heard"]
    assert answer["is_error"] is True and "at least 2" in answer["content"][0]["text"]
    assert world["interviews"].open_in(THREAD) is None and world["inbox"].threads.known[THREAD].notes == []
