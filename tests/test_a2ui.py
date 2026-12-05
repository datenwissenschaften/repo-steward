import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from a2ui.core.basic_catalog.v1_0 import BasicCatalog
from a2ui.core.processing.message_processor import MessageProcessor
from pywebpush import WebPushException
from requests import Response

from repo_steward.config import Theme
from repo_steward.console import push, stream
from repo_steward.console.a2ui import IDENTIFIER, Component, Surface, created, text
from repo_steward.console.cards import item_card
from repo_steward.console.display import MAINTAINER, STATE, WORKING, Display, Entry, Listed, View
from repo_steward.console.notes import thread_view
from repo_steward.console.producers import Producers, Upload, card_of
from repo_steward.console.push import Pusher, Subscription
from repo_steward.console.report import Report, group_text
from repo_steward.console.screens import backlog, compose, notice, plans, replies
from repo_steward.console.shortcuts import Shortcuts, report_card
from repo_steward.console.stream import changes, events
from repo_steward.console.times import Moment
from repo_steward.console.web import theme_css
from repo_steward.proposals import Proposal
from repo_steward.state import Note, PlanWork
from tests.test_console_scenarios import ARTICLE, DAILY, FONT, NEW_TEST, SUBSCRIPTION, ZONE
from tests.test_lifecycle import OPEN, URL, item, maintainer
from tests.test_workbench import BACKEND

ENABLE = Proposal("e1f2a3b4", "a1b2", "main, home-lab", ("enable", "0123456789abcdef", "d" * 64), "uptime-steps")


def opened_form() -> tuple[list[Component], dict[str, Any]]:
    shortcuts = Shortcuts((NEW_TEST,), httpx.HTTPTransport())
    shortcuts.press(0)
    return shortcuts.compose_parts()


MOMENT = Moment(datetime(2026, 12, 5, 9, 0, tzinfo=UTC), ZONE)


def surfaces() -> list[Surface]:
    shown = item(False, False, maintainer("🔧 Working on it", f"Pull request: <{URL}>"), (OPEN,))
    asking = replace(shown, proposals=(ENABLE,))
    working = PlanWork(
        False, None, "suite", "2. Media pipeline: the clips, the stills and the music in one place", None, None, 0, []
    )
    paused = PlanWork(True, None, None, None, None, None, 0, [])
    limited = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    said = [Note("Maintainer", "✅ The music-ab plan is finished.", "2026-12-05T08:00:00+00:00")]
    return [
        compose([], {}, False),
        compose(*opened_form(), True),
        report_card(1, "Yesterday's numbers", [group_text(group) for group in Report.model_validate(DAILY).groups]),
        *(surface for surface, _ in plans(working, limited, MOMENT)),
        *(surface for surface, _ in plans(paused, None, MOMENT)),
        backlog(
            "🐞 2 older Bugsink issues stay open\nEach gets a card once it recurs.\n- RETRO-SPEEDLAB-OPS-4: Relay down"
        )[0],
        *(surface for surface, _ in replies(said, MOMENT)),
        notice("Queued next."),
        item_card(asking, BACKEND, MOMENT),
        *thread_view(asking, BACKEND, MOMENT).surfaces,
    ]


@pytest.mark.parametrize("surface", surfaces(), ids=lambda surface: f"{surface.id}-{len(surface.components)}")
def test_every_surface_is_valid_a2ui_for_the_basic_catalog(surface: Surface) -> None:
    processor = MessageProcessor([BasicCatalog()])

    assert processor.process_messages_with_errors([created(surface)]) == []
    assert all(IDENTIFIER.fullmatch(component["id"]) for component in surface.components)


def test_a_producer_card_is_valid_a2ui_and_needs_a_root() -> None:
    card = card_of("article-12", Upload.model_validate(ARTICLE))
    processor = MessageProcessor([BasicCatalog()])
    rootless = {**ARTICLE, "components": [{"id": "lonely", "component": "Text", "text": "Hi"}]}

    assert (
        processor.process_messages_with_errors([created(Surface("producer-article-12", tuple(card.components), {}))])
        == []
    )
    hyphenated = {
        **ARTICLE,
        "components": [
            {"id": "root", "component": "Text", "text": "Hi"},
            {"id": "not-an-identifier", "component": "Text", "text": "Hi"},
        ],
    }
    with pytest.raises(ValueError, match="root"):
        card_of("article-13", Upload.model_validate(rootless))
    with pytest.raises(ValueError, match="identifiers"):
        card_of("article-14", Upload.model_validate(hyphenated))
    with pytest.raises(ValueError):
        Upload.model_validate({**ARTICLE, "components": [{"id": "root", "component": "Marquee"}]})


def test_the_stream_creates_updates_and_deletes_only_what_changed() -> None:
    first, second = Surface("a", (text("root", "one", "body"),), {}), Surface("b", (text("root", "two", "body"),), {})
    changed = Surface("a", (text("root", "uno", "body"),), {})

    assert [list(message)[1] for message in changes({}, {"a": first, "b": second})] == ["createSurface"] * 2
    assert changes({"a": first}, {"a": first}) == []
    assert [list(message)[1] for message in changes({"a": first}, {"a": changed})] == [
        "updateComponents",
        "updateDataModel",
    ]
    assert changes({"a": first, "b": second}, {"b": second}) == [
        {"version": "1.0", "deleteSurface": {"surfaceId": "a"}}
    ]


def streamed(display: Display, thread: str | None) -> list[dict[str, str]]:
    async def collected() -> list[dict[str, str]]:
        return [event async for event in events(display, Producers(Path("/nonexistent")), thread)]

    return asyncio.run(collected())


def created_ids(sent: list[dict[str, str]]) -> list[str]:
    return [json.loads(event["data"])["createSurface"]["surfaceId"] for event in sent if "event" not in event]


def test_a_stream_sends_the_board_its_layout_and_a_new_notice_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stream, "STREAM_SECONDS", 0.0)
    display = Display()
    thread = Surface("thread-a1b2", (text("root", "hi", "body"),), {})
    listed = (Listed("a1b2", "Fix it", "🔧 Working on it", WORKING, "just now"),)
    board = View((compose([], {}, False),), ())
    display.show(board, {"a1b2": View((thread,), (Entry(thread.id, STATE, MAINTAINER),))}, listed)
    before = streamed(display, None)
    display.tell("Queued next.")
    inside = streamed(display, "a1b2")

    assert created_ids(before) == ["compose"]
    assert json.loads(before[-1]["data"]) == {
        "messages": [],
        "threads": [
            {"thread": "a1b2", "title": "Fix it", "headline": "🔧 Working on it", "section": WORKING, "ago": "just now"}
        ],
    }
    assert created_ids(inside) == ["thread-a1b2"]
    assert json.loads(inside[-1]["data"])["messages"] == [
        {"surface": "thread-a1b2", "section": STATE, "author": MAINTAINER}
    ]
    assert created_ids(streamed(display, "ffffffff")) == []


def test_a_theme_overrides_only_the_console_hooks() -> None:
    theme = Theme(
        scheme="dark",
        accent="#e6b85c",
        on_accent="#120f12",
        background="#120f12",
        surface="#1d171c",
        text="#fff8e8",
        heading_font=None,
        scanlines=False,
    )
    themed = theme.model_copy(update={"heading_font": FONT, "scanlines": True})

    assert theme_css(None) == ""
    assert theme_css(theme) == (
        ":root:root { color-scheme: dark; --steward-accent: #e6b85c; --steward-on-accent: #120f12; "
        "--steward-background: #120f12; --steward-surface: #1d171c; --steward-text: #fff8e8; "
        "--steward-scanlines: none; }\n"
    )
    assert theme_css(themed).startswith('@font-face { font-family: "steward-heading"; src: url("/theme/heading.woff2")')
    assert '--steward-heading-font: "steward-heading", ui-monospace, monospace;' in theme_css(themed)


def test_an_expired_phone_is_dropped_and_a_failing_push_service_only_warns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    answers = iter([410, 503])

    def refused(subscription: dict[str, Any], data: str, key: str, claims: dict[str, str], **sent: Any) -> None:
        response = Response()
        response.status_code = next(answers)
        raise WebPushException("refused", response=response)

    monkeypatch.setattr(push, "webpush", refused)
    pusher = Pusher(tmp_path, "key", "https://steward.example.com")
    pusher.add(Subscription.model_validate(SUBSCRIPTION))
    pusher.add(Subscription.model_validate({**SUBSCRIPTION, "endpoint": "https://push.example.com/send/b2"}))
    pusher("a1b2", "Fix it", "✅ Fixed.")

    assert [kept.endpoint for kept in Pusher(tmp_path, "key", "https://steward.example.com").subscriptions] == [
        "https://push.example.com/send/b2"
    ]
