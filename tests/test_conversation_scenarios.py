from concurrent.futures import Future
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward.console import workbench as workbench_module
from repo_steward.console.a2ui import LABEL, Surface
from repo_steward.console.display import DONE, NEEDS, WORKING, Display, View
from repo_steward.console.lifecycle import OWNER_NOTE
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.console.workbench import Workbench
from repo_steward.followups import Outcome
from repo_steward.inbox import Inbox
from repo_steward.interviews import Interviews
from repo_steward.proposals import Proposal, Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import OWNER_REQUEST, Note, Request
from tests.conftest import run_now

scenarios("conversation.feature")

BACKEND = "https://api.example.com"
ZONE = ZoneInfo("Africa/Johannesburg")
NEEDS_NOTE = OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault.\nThe uptime check reads it at start.")
PULL = "https://github.com/acme/game/pull/41"
RETIRE = Proposal("0a1b2c3d", "", "main", ("retire",), "47 retired containers hold 9 GB")

Components = dict[str, dict[str, Any]]


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    pulls: dict[str, tuple[str, str, str | None]] = {}
    monkeypatch.setattr(workbench_module, "pull_state", lambda token, repository, number: pulls[number])
    inbox = Inbox(tmp_path, lambda text: None, lambda thread, title, body: None)
    sessions = Sessions(inbox, lambda request: Outcome((), (), "done"), lambda: False, lambda thread: None)
    proposals = Proposals(tmp_path / "proposals")
    display = Display()
    shortcuts = Shortcuts((), httpx.HTTPTransport())
    interviews = Interviews(run_now, inbox.threads, timedelta(minutes=20))
    workbench = Workbench(inbox, sessions, None, proposals, display, ("token", BACKEND), shortcuts, ZONE, interviews)
    return {
        "inbox": inbox,
        "sessions": sessions,
        "proposals": proposals,
        "display": display,
        "pulls": pulls,
        "workbench": workbench,
    }


def opened(world: dict[str, Any], thread: str, text: str, alert: bool) -> None:
    world["inbox"].threads.open(thread, text, alert, False)


@given("a thread that needs the owner, a thread in work and a finished thread")
def three_threads(world: dict[str, Any]) -> None:
    opened(world, "a1", "Check the uptime of the website", False)
    world["inbox"].threads.said("a1", "Is the site up?")
    world["inbox"].threads.note("a1", NEEDS_NOTE)
    opened(world, "b2", "Make the HUD clock bigger", False)
    world["inbox"].queue(Request(OWNER_REQUEST, "m2", "b2", "Make the HUD clock bigger"))
    world["sessions"].running, world["sessions"].current = Future(), world["inbox"].state.pending[0]
    opened(world, "c3", "Free some disk", False)
    world["inbox"].threads.note("c3", "✅ The disk has room again.")


@given("a session proposed retire on main in the thread in work")
def proposed(world: dict[str, Any]) -> None:
    world["proposals"].add(replace(RETIRE, thread="b2"))


@given("a session proposed retire on main in the thread that needs the owner")
def proposed_to_owner(world: dict[str, Any]) -> None:
    world["proposals"].add(replace(RETIRE, thread="a1"))


@given(parsers.parse('a Bugsink alert "{title}"'))
def alert(world: dict[str, Any], title: str) -> None:
    opened(world, "d4", f"{title}\n12 events since 3 Dec.", True)


@given(parsers.parse('the thread in work opened pull request 41 "{title}" with CI running'))
def pull_request(world: dict[str, Any], title: str) -> None:
    world["pulls"]["41"] = (title, "CI running", None)
    world["inbox"].threads.note("b2", f"🔀 Opened {PULL}")


@given("the finished thread's last note is 2 hours old")
def two_hours(world: dict[str, Any]) -> None:
    notes = world["inbox"].threads.known["c3"].notes
    at = (datetime.now(UTC) - timedelta(hours=2, minutes=1)).isoformat(timespec="seconds")
    notes[-1] = Note(notes[-1].author, notes[-1].text, at)


@given(parsers.parse('a thread whose answer is "{text}"'))
def long_answer(world: dict[str, Any], text: str) -> None:
    opened(world, "e5", "Port the website", False)
    world["answer"] = text.replace("\\n", "\n")
    world["inbox"].threads.note("e5", world["answer"])


@given(parsers.parse('the plan "{plan}" works on "{step}"'))
def plan_works(world: dict[str, Any], plan: str, step: str) -> None:
    world["inbox"].state.plans.plan, world["inbox"].state.plans.step = plan, step


@given("the owner paused the plans")
def plans_paused(world: dict[str, Any]) -> None:
    world["inbox"].state.plans.paused = True


@when("the console shows the conversation")
def shows(world: dict[str, Any]) -> None:
    world["workbench"].poll()


@when("the console opens that thread")
def opens_answer(world: dict[str, Any]) -> None:
    world["workbench"].poll()
    world["thread"] = world["display"].screen.threads["e5"]


@when("the console opens the thread that needs the owner")
def opens_needs(world: dict[str, Any]) -> None:
    world["workbench"].poll()
    world["thread"] = world["display"].screen.threads["a1"]


def board(world: dict[str, Any]) -> View:
    shown: View = world["display"].screen.board
    return shown


def surface(view: View, id: str) -> Components:
    [found] = [shown for shown in view.surfaces if shown.id == id]
    return {component["id"]: component for component in found.components}


def section_of(view: View, id: str) -> str:
    [found] = [entry.section for entry in view.entries if entry.surface == id]
    return found


def label(card: Components, button: str) -> str:
    return str(card[LABEL.format(id=button)]["text"])


def buttons(card: Components) -> list[str]:
    return [label(card, child) for child in card["actions"]["children"] if child != "menu"]


def menu(card: Components) -> list[str]:
    return [label(card, child) for child in card["menu_items"]["children"]] if "menu" in card else []


def texts(components: Components) -> list[str]:
    return [str(component["text"]) for component in components.values() if component["component"] == "Text"]


@then("the messages come as Needs you, Working on it and Done")
def sections(world: dict[str, Any]) -> None:
    items = [entry for entry in board(world).entries if entry.surface.startswith("item-")]
    assert [(entry.surface, entry.section) for entry in items] == [
        ("item-a1", NEEDS),
        ("item-b2", WORKING),
        ("item-c3", DONE),
    ]


@then("the side list names each thread with its section and its headline")
def side_list(world: dict[str, Any]) -> None:
    listed = world["display"].screen.listed
    assert [(item.thread, item.title, item.section) for item in listed] == [
        ("a1", "Check the uptime of the website", NEEDS),
        ("b2", "Make the HUD clock bigger", WORKING),
        ("c3", "Free some disk", DONE),
    ]
    assert listed[0].headline == "🧑 Add `UPTIME_URL` to the vault."
    assert listed[2].ago == "just now"


@then("the thread that needs the owner shows Retry and a menu with Done, check again and Dismiss")
def needs_buttons(world: dict[str, Any]) -> None:
    card = surface(board(world), "item-a1")
    assert buttons(card) == ["Retry"] and menu(card) == ["Done, check again", "Dismiss"]
    assert card["title"]["action"] == {"event": {"name": "open", "context": {"thread": "a1"}}}


@then("the thread that needs the owner shows Approve and Deny and a menu with Retry, Done, check again and Dismiss")
def approval_buttons(world: dict[str, Any]) -> None:
    card = surface(board(world), "item-a1")
    assert buttons(card) == ["Approve", "Deny"] and card["actions"]["children"][-1] == "menu"
    assert menu(card) == ["Retry", "Done, check again", "Dismiss"]


@then("the thread in work shows no button")
def working_buttons(world: dict[str, Any]) -> None:
    card = surface(board(world), "item-b2")
    assert "actions" not in card and menu(card) == []


@then("the finished thread shows Dismiss and a menu with Work on it again")
def done_buttons(world: dict[str, Any]) -> None:
    card = surface(board(world), "item-c3")
    assert buttons(card) == ["Dismiss"] and menu(card) == ["Work on it again"]


@then("the thread in work moves to Needs you with Approve and Deny in sight")
def approval(world: dict[str, Any]) -> None:
    card = surface(board(world), "item-b2")
    assert section_of(board(world), "item-b2") == NEEDS
    assert buttons(card) == ["Approve", "Deny"]
    assert "🧑 Run `retire` on main?" in texts(card)


@then(parsers.parse('its message is titled "{title}" with "{small}" in small text'))
def alert_title(world: dict[str, Any], title: str, small: str) -> None:
    card = surface(board(world), "item-d4")
    assert label(card, "title") == f"**{title}**"
    assert card["meta"]["variant"] == "caption" and card["meta"]["text"].startswith(f"{small} · ")


@then(parsers.parse('the thread in work shows the chip "{chip}"'))
def chip(world: dict[str, Any], chip: str) -> None:
    card = surface(board(world), "item-b2")
    assert label(card, "pull_0") == chip
    assert card["pull_0"]["action"]["functionCall"]["args"] == {"url": PULL}
    assert not any(PULL in text for text in texts(card))


@then(parsers.parse('its thread shows the note as "{note}"'))
def linked_note(world: dict[str, Any], note: str) -> None:
    view = world["display"].screen.threads["b2"]
    shown = [text for id in (entry.surface for entry in view.entries) for text in texts(surface(view, id))]
    assert note in shown


@then(parsers.parse('the finished thread says "{ago}"'))
def ago(world: dict[str, Any], ago: str) -> None:
    assert surface(board(world), "item-c3")["meta"]["text"] == ago


def note_surfaces(view: View) -> list[Surface]:
    notes = {entry.surface for entry in view.entries if entry.section == "notes"}
    return [shown for shown in view.surfaces if shown.id in notes]


@then(parsers.parse('the note reads "{headline}" with "{why}" below it'))
def summarized(world: dict[str, Any], headline: str, why: str) -> None:
    last = {component["id"]: component for component in note_surfaces(world["thread"])[-1].components}
    assert last["headline"]["text"] == headline and last["why"]["text"] == why


@then("its More holds the whole text without an ellipsis")
def more(world: dict[str, Any]) -> None:
    last = {component["id"]: component for component in note_surfaces(world["thread"])[-1].components}
    assert last["more_text"]["text"] == "  \n".join(world["answer"].splitlines())
    assert not any("…" in text for text in texts(last))


@then(parsers.parse('a message in Working on it reads "{line}"'))
def plan_message(world: dict[str, Any], line: str) -> None:
    assert section_of(board(world), "plan") == WORKING
    assert surface(board(world), "plan")["headline"]["text"] == line


@then("no surface is a Plans box")
def no_plans_box(world: dict[str, Any]) -> None:
    assert "plans" not in [shown.id for shown in board(world).surfaces]


@then("the input's menu holds Pause plans")
def pause_in_menu(world: dict[str, Any]) -> None:
    compose = surface(board(world), "compose")
    assert menu(compose) == ["Pause plans"]
    assert compose["pause"]["action"] == {"event": {"name": "command", "context": {"text": "pause plans"}}}


@then(parsers.parse('a message in Needs you reads "{line}" with the one button Resume plans'))
def paused_message(world: dict[str, Any], line: str) -> None:
    assert section_of(board(world), "plan") == NEEDS
    plan = surface(board(world), "plan")
    assert plan["headline"]["text"] == line and buttons(plan) == ["Resume plans"]


@then("its notes come oldest first, the owner's on one side and the maintainer's on the other")
def thread_notes(world: dict[str, Any]) -> None:
    view = world["thread"]
    notes = [entry for entry in view.entries if entry.section == "notes"]
    assert [entry.author for entry in notes] == ["owner", "owner", "maintainer"]
    headlines = [{part["id"]: part for part in shown.components}["headline"]["text"] for shown in note_surfaces(view)]
    assert headlines == ["Check the uptime of the website", "Is the site up?", "🧑 Add `UPTIME_URL` to the vault."]


@then("its state and buttons follow the notes, and the reply input comes last")
def thread_state(world: dict[str, Any]) -> None:
    view = world["thread"]
    assert [entry.section for entry in view.entries][-1] == "state"
    assert [shown.id for shown in view.surfaces][-1] == "compose"
    assert buttons(surface(view, "thread-a1")) == ["Retry"]
    assert "reply" in surface(view, "compose")


@then("the input has no chips above it")
def no_chips(world: dict[str, Any]) -> None:
    assert "shortcuts" not in surface(board(world), "compose")
