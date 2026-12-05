import asyncio
import json
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import asdict
from typing import Any

from repo_steward.console.a2ui import Message, Surface, created, deleted, updated
from repo_steward.console.display import NEEDS, SERVICE, Display, Entry, Screen, View
from repo_steward.console.producers import Producers
from repo_steward.console.screens import notice

TICK_SECONDS = 1.0
# the browser reconnects on its own, so a stream ends now and then and starts again from a fresh renderer
STREAM_SECONDS = 300.0
INDEX_EVENT = "index"


def changes(sent: Mapping[str, Surface], now: Mapping[str, Surface]) -> list[Message]:
    found = [deleted(surface) for surface in sent if surface not in now]
    for key, surface in now.items():
        if key not in sent:
            found.append(created(surface))
        elif sent[key] != surface:
            found += updated(surface)
    return found


# a thread's own view, or the board with the cards of other services, which always wait for the owner
def view(screen: Screen, producers: Producers, thread: str | None) -> View:
    if thread is not None:
        return screen.threads.get(thread, View((), ()))
    cards = producers.surfaces()
    entries = tuple(Entry(card.id, NEEDS, SERVICE) for card in cards)
    return View((*screen.board.surfaces, *cards), (*screen.board.entries, *entries))


# the console's layout beside the A2UI messages: where each message sits and the side list of threads
def index(screen: Screen, shown: View) -> dict[str, Any]:
    return {"messages": [asdict(entry) for entry in shown.entries], "threads": [asdict(kept) for kept in screen.listed]}


async def events(display: Display, producers: Producers, thread: str | None) -> AsyncIterator[dict[str, str]]:
    sent: dict[str, Surface] = {}
    placed: dict[str, Any] | None = None
    told = display.screen.notice[0]
    ends = time.monotonic() + STREAM_SECONDS
    while True:
        screen = display.screen
        shown = view(screen, producers, thread)
        now = {surface.id: surface for surface in shown.surfaces}
        if screen.notice[0] > told:
            told = screen.notice[0]
            now[notice(screen.notice[1]).id] = notice(screen.notice[1])
        elif (kept := notice("").id) in sent:
            now[kept] = sent[kept]
        for message in changes(sent, now):
            yield {"data": json.dumps(message)}
        if (layout := index(screen, shown)) != placed:
            yield {"event": INDEX_EVENT, "data": json.dumps(layout)}
            placed = layout
        sent = now
        if time.monotonic() >= ends:
            return
        await asyncio.sleep(TICK_SECONDS)
