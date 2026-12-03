from datetime import UTC, datetime
from typing import Any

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
from repo_steward.state import Note

URL = "https://github.com/RetroSpeedLab/retro-speedlab-lakehouse/pull/14"
OPEN = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "CI running", None)
MERGED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "merged", "2026-11-24T16:45:00Z")
CLOSED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "closed", None)


BACKEND = "https://api.example.com"


def maintainer(*texts: str) -> tuple[Note, ...]:
    return tuple(Note("Maintainer", text, f"2026-11-24T16:{minute:02}:00+00:00") for minute, text in enumerate(texts))


def components(phase_item: Item) -> dict[str, dict[str, Any]]:
    return {component["id"]: component for component in item_card(phase_item, BACKEND).components}


# the work buttons of a card, without the link into its thread that every card has
def buttons(phase_item: Item) -> list[str]:
    shown = components(phase_item)
    work = [child for child in shown["controls"]["children"] if child != "open"]
    return [shown[LABEL.format(id=button)]["text"] for button in work]


def item(running: bool, pending: bool, history: tuple[Note, ...], pulls: tuple[PullRequest, ...]) -> Item:
    shown = status(running, pending, False, None, history, pulls, True)
    title = "RETRO-SPEEDLAB-OPS-2 · warning · Airflow job failed"
    return Item("a1b2", shown, title, "Summary.", history, pulls, ())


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
            "🕒 Fix merged at 24 Nov 16:45 UTC, waiting for Bugsink to confirm",
            [],
        ),
        (
            False,
            False,
            maintainer("I changed nothing.", OWNER_NOTE.format(reason="the disk of Main is full")),
            (),
            OWNER,
            "🧑 Needs the owner: the disk of Main is full",
            [CHECK_LABEL, "Work on it again", "Dismiss"],
        ),
        (
            False,
            False,
            maintainer(OPENED_NOTE.format(url=URL)),
            (CLOSED_PULL,),
            OWNER,
            "🧑 Needs the owner: PR #14 was closed without a merge",
            [CHECK_LABEL, "Work on it again", "Dismiss"],
        ),
        (
            False,
            False,
            maintainer(OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault."), "✅ The sync is green again."),
            (),
            DONE,
            "✅ The sync is green again.",
            ["Work on it again", "Dismiss"],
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
    request = Item("101", working, "Make the clock bigger", "Asked.", (), (), ())

    assert merged.line == "🔀 PR #14 merged at 24 Nov 16:45 UTC"
    assert buttons(request) == []


def test_a_paused_item_says_until_when() -> None:
    until = datetime(2026, 11, 25, 3, 0, tzinfo=UTC)

    assert status(False, True, False, until, (), (), True).line == "⏸️ Paused for the usage limit until 25 Nov 03:00 UTC"


def test_a_card_shows_each_thread_line_once_and_never_repeats_its_status() -> None:
    needs = OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault.")
    history = maintainer(WORKING_NOTE, "🖥️ home-lab · journal cron 60 → ok", WORKING_NOTE, needs)
    shown = "\n".join(part["text"] for part in components(item(False, False, history, ())).values() if "text" in part)

    assert shown.count(needs) == 1 and shown.count(WORKING_NOTE) == 1
    assert "**Maintainer** · 24 Nov 16:01 UTC  \n🖥️ home-lab · journal cron 60 → ok" in shown


def test_a_card_links_its_pull_request() -> None:
    shown = components(item(False, False, maintainer(OPENED_NOTE.format(url=URL)), (OPEN,)))

    assert shown["pull_0"]["action"] == {"functionCall": {"@call": "openUrl", "args": {"url": URL}}}
    assert shown["pull_0_label"]["text"] == "PR #14 · fix(maintenance): stop at 30 minutes · CI running"
