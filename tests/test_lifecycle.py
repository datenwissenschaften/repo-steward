from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from repo_steward.console.a2ui import LABEL
from repo_steward.console.cards import CHECK_LABEL, item_card
from repo_steward.console.items import DONE, MERGED, OWNER, PULL_OPEN, WAITING, WORKING, Item, PullRequest
from repo_steward.console.lifecycle import (
    MERGED_NOTE,
    NO_CHANGE,
    OPENED_NOTE,
    OWNER_NOTE,
    QUEUED_LINE,
    RED_NOTE,
    REGRESSED_NOTE,
    RETRY_NOTE,
    WORKING_NOTE,
    status,
)
from repo_steward.console.times import Moment
from repo_steward.state import Note

URL = "https://github.com/RetroSpeedLab/retro-speedlab-lakehouse/pull/14"
OPEN = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "CI running", None)
MERGED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "merged", "2026-11-24T16:45:00Z")
CLOSED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "closed", None)


BACKEND = "https://api.example.com"


def maintainer(*texts: str) -> tuple[Note, ...]:
    return tuple(Note("Maintainer", text, f"2026-11-24T16:{minute:02}:00+00:00") for minute, text in enumerate(texts))


MOMENT = Moment(datetime(2026, 11, 24, 18, 0, tzinfo=UTC), ZoneInfo("Africa/Johannesburg"))


def components(phase_item: Item) -> dict[str, dict[str, Any]]:
    return {component["id"]: component for component in item_card(phase_item, BACKEND, MOMENT).components}


# the buttons of a card, those in sight and then those in its menu
def buttons(phase_item: Item) -> list[str]:
    shown = components(phase_item)
    sight = [child for child in shown["actions"]["children"] if child != "menu"] if "actions" in shown else []
    tucked = shown["menu_items"]["children"] if "menu_items" in shown else []
    return [shown[LABEL.format(id=button)]["text"] for button in [*sight, *tucked]]


def item(running: bool, pending: bool, history: tuple[Note, ...], pulls: tuple[PullRequest, ...]) -> Item:
    shown = status(running, pending, False, None, history, pulls, True)
    title = "RETRO-SPEEDLAB-OPS-2 · warning · Airflow job failed"
    return Item("a1b2", True, "2026-11-24T15:00:00+00:00", shown, title, "Summary.", history, pulls, (), None)


@pytest.mark.parametrize(
    ("running", "pending", "history", "pulls", "phase", "line", "labels"),
    [
        (False, True, (), (), WAITING, QUEUED_LINE, ["Work on it now", "Dismiss"]),
        (True, True, maintainer(WORKING_NOTE), (), WORKING, WORKING_NOTE, []),
        (
            False,
            False,
            maintainer(WORKING_NOTE, OPENED_NOTE.format(url=URL)),
            (OPEN,),
            PULL_OPEN,
            "🔀 PR #14 · CI running",
            [],
        ),
        (
            False,
            True,
            maintainer(OPENED_NOTE.format(url=URL), RED_NOTE.format(url=URL, runs="CI")),
            (OPEN,),
            WAITING,
            f"{QUEUED_LINE} · {RED_NOTE.format(url=URL, runs='CI')}",
            ["Work on it now", "Dismiss"],
        ),
        (
            False,
            False,
            maintainer(OPENED_NOTE.format(url=URL), MERGED_NOTE.format(url=URL)),
            (MERGED_PULL,),
            MERGED,
            "🕒 Fix merged, waiting for Bugsink to confirm",
            [],
        ),
        (
            False,
            False,
            maintainer("I changed nothing.", OWNER_NOTE.format(reason="the disk of Main is full")),
            (),
            OWNER,
            "🧑 the disk of Main is full",
            [CHECK_LABEL, "Retry", "Dismiss"],
        ),
        (
            False,
            False,
            maintainer(OPENED_NOTE.format(url=URL)),
            (CLOSED_PULL,),
            OWNER,
            "🧑 PR #14 was closed without a merge",
            [CHECK_LABEL, "Retry", "Dismiss"],
        ),
        (
            False,
            False,
            maintainer(OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault."), "✅ The sync is green again."),
            (),
            DONE,
            "✅ The sync is green again.",
            ["Dismiss", "Work on it again"],
        ),
        (False, True, maintainer(REGRESSED_NOTE), (), WAITING, f"{QUEUED_LINE} · {REGRESSED_NOTE}", None),
        (False, True, maintainer(RETRY_NOTE.format(reason="the run failed")), (), WAITING, None, None),
    ],
)
def test_every_state_has_its_line_and_only_its_buttons(
    running: bool,
    pending: bool,
    history: tuple[Note, ...],
    pulls: tuple[PullRequest, ...],
    phase: str,
    line: str | None,
    labels: list[str] | None,
) -> None:
    shown = item(running, pending, history, pulls)

    assert shown.status.phase == phase
    assert line is None or shown.status.line == line
    assert labels is None or buttons(shown) == labels


def test_cards_from_before_the_lifecycle_take_their_state_from_the_thread() -> None:
    merged = item(False, False, maintainer(f"Merged {URL} after its CI passed."), (MERGED_PULL,))
    unchanged = item(False, False, maintainer("I couldn't find a cause in the code."), ())

    assert (merged.status.phase, unchanged.status.phase) == (MERGED, OWNER)
    assert unchanged.status.line == OWNER_NOTE.format(reason=NO_CHANGE)


def test_an_owner_request_shows_its_merge_and_a_working_request_has_no_buttons() -> None:
    merged = status(False, False, False, None, maintainer(MERGED_NOTE.format(url=URL)), (MERGED_PULL,), False)
    working = status(True, True, False, None, (), (), False)
    request = Item(
        "101", False, "2026-11-24T15:00:00+00:00", working, "Make the clock bigger", "Asked.", (), (), (), None
    )

    assert merged.line == "🔀 PR #14 merged"
    assert buttons(request) == []


def test_a_paused_item_says_it_waits_for_the_usage_limit() -> None:
    until = datetime(2026, 11, 25, 3, 0, tzinfo=UTC)

    assert status(False, True, False, until, (), (), True).line == "⏸️ Paused for the usage limit"


def test_a_card_shows_its_status_once_and_the_time_of_its_last_note() -> None:
    needs = OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault.")
    history = maintainer(WORKING_NOTE, "🖥️ home-lab · journal cron 60 → ok", WORKING_NOTE, needs)
    shown = components(item(False, False, history, ()))
    texts = "\n".join(str(part["text"]) for part in shown.values() if "text" in part)

    assert texts.count(needs) == 1 and WORKING_NOTE not in texts
    assert shown["meta"]["text"] == "RETRO-SPEEDLAB-OPS-2 · warning · 1 h ago"


def test_a_card_links_its_pull_request() -> None:
    shown = components(item(False, False, maintainer(OPENED_NOTE.format(url=URL)), (OPEN,)))

    assert shown["pull_0"]["action"] == {"functionCall": {"@call": "openUrl", "args": {"url": URL}}}
    assert shown["pull_0_label"]["text"] == "PR #14 · fix(maintenance): stop at 30 minutes · CI running"
