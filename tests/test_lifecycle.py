from datetime import UTC, datetime

import pytest

from repo_steward.interface.cards import (
    CHECK_LABEL,
    DONE,
    MERGED,
    OWNER,
    PULL_OPEN,
    WAITING,
    WORKING,
    Comment,
    Item,
    PullRequest,
    item_card,
)
from repo_steward.interface.components import TEXT_DISPLAY
from repo_steward.interface.lifecycle import (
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

URL = "https://github.com/RetroSpeedLab/retro-speedlab-lakehouse/pull/14"
OPEN = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "CI running", None)
MERGED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "merged", "2026-11-24T16:45:00Z")
CLOSED_PULL = PullRequest(URL, "fix(maintenance): stop at 30 minutes", "closed", None)


def maintainer(*texts: str) -> tuple[Comment, ...]:
    return tuple(Comment("Maintainer", text) for text in texts)


def buttons(phase_item: Item) -> list[str]:
    [container] = item_card(phase_item)["components"]
    last = container["components"][-1]
    return [button["label"] for button in last["components"]] if last["type"] == 1 else []


def item(running: bool, pending: bool, history: tuple[Comment, ...], pulls: tuple[PullRequest, ...]) -> Item:
    shown = status(running, pending, False, None, history, pulls, True)
    return Item("a1b2", shown, "RETRO-SPEEDLAB-OPS-2", "Airflow job failed", "warning", "Summary.", history, pulls, ())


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
            ["PR #14"],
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
    history: tuple[Comment, ...],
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
    request = Item("101", working, None, "Make the clock bigger", None, "Asked.", (), (), ())

    assert merged.line == "🔀 PR #14 merged at 24 Nov 16:45 UTC"
    assert buttons(request) == []


def test_a_paused_item_says_until_when() -> None:
    until = datetime(2026, 11, 25, 3, 0, tzinfo=UTC)

    assert status(False, True, False, until, (), (), True).line == "⏸️ Paused for the usage limit until 25 Nov 03:00 UTC"


def test_a_card_shows_each_thread_line_once_and_never_repeats_its_status() -> None:
    needs = OWNER_NOTE.format(reason="Add `UPTIME_URL` to the vault.")
    history = maintainer(WORKING_NOTE, "🖥️ home-lab · journal cron 60 → ok", WORKING_NOTE, needs)
    [container] = item_card(item(False, False, history, ()))["components"]
    shown = "\n".join(part["content"] for part in container["components"] if part["type"] == TEXT_DISPLAY)

    assert shown.count(needs) == 1 and shown.count(WORKING_NOTE) == 1
    assert "**Maintainer:** 🖥️ home-lab · journal cron 60 → ok" in shown
