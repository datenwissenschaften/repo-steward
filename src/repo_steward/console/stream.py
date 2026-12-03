import asyncio
import json
import time
from collections.abc import AsyncIterator, Mapping

from repo_steward.console.a2ui import Message, Surface, created, deleted, updated
from repo_steward.console.display import Display, Screen
from repo_steward.console.producers import Producers
from repo_steward.console.screens import notice

TICK_SECONDS = 1.0
# the browser reconnects on its own, so a stream ends now and then and starts again from a fresh renderer
STREAM_SECONDS = 300.0


def changes(sent: Mapping[str, Surface], now: Mapping[str, Surface]) -> list[Message]:
    found = [deleted(surface) for surface in sent if surface not in now]
    for key, surface in now.items():
        if key not in sent:
            found.append(created(surface))
        elif sent[key] != surface:
            found += updated(surface)
    return found


def view(screen: Screen, producers: Producers, thread: str | None) -> dict[str, Surface]:
    shown: tuple[Surface, ...]
    if thread is not None:
        shown = (screen.threads[thread],) if thread in screen.threads else ()
    else:
        shown = (*screen.board, *producers.surfaces())
    return {surface.id: surface for surface in shown}


async def events(display: Display, producers: Producers, thread: str | None) -> AsyncIterator[dict[str, str]]:
    sent: dict[str, Surface] = {}
    told = display.screen.notice[0]
    ends = time.monotonic() + STREAM_SECONDS
    while True:
        screen = display.screen
        now = view(screen, producers, thread)
        if screen.notice[0] > told:
            told = screen.notice[0]
            now[notice(screen.notice[1]).id] = notice(screen.notice[1])
        elif (kept := notice("").id) in sent:
            now[kept] = sent[kept]
        for message in changes(sent, now):
            yield {"data": json.dumps(message)}
        sent = now
        if time.monotonic() >= ends:
            return
        await asyncio.sleep(TICK_SECONDS)
