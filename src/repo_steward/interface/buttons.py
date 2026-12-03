import time
from collections.abc import Callable
from queue import Empty, SimpleQueue
from threading import Thread

import httpx
from loguru import logger

from repo_steward.interface.cards import (
    CHECK,
    DISMISS,
    ITEM,
    OWNER,
    WORK,
    WORK_LABELS,
    WORKING,
    Item,
    deny_button,
    proposal_button,
)
from repo_steward.interface.clicks import Click, DiscordClicks
from repo_steward.interface.workbench import Held, Workbench
from repo_steward.state import OWNER_REQUEST, VERIFY
from repo_steward.threads import CHECK_AGAIN, WORK_AGAIN

WAIT_SECONDS = 20
RETRY_SECONDS = 5
GONE = "This card is gone: its item was dismissed or resolved."
STALE = "That button no longer applies. Now: {line}"
RUNNING = "Already working on it; the card shows how it ends."
NEXT = "Queued next: it starts as soon as the current session ends."
PAUSED = "Queued, but the sessions are paused for the usage limit until {until:%d %b %H:%M} UTC; it starts then."
FAILED = "That did not work: {error!r}. It is logged and reported to Bugsink."


class Buttons:
    def __init__(
        self, workbench: Workbench, clicks: DiscordClicks, approve: Callable[[str], None], deny: Callable[[str], None]
    ) -> None:
        self.workbench = workbench
        self.clicks = clicks
        self.approve = approve
        self.deny = deny
        self.arrived: SimpleQueue[Click] = SimpleQueue()

    def start(self) -> None:
        Thread(target=self.fetch, daemon=True).start()

    def fetch(self) -> None:
        while True:
            try:
                for click in self.clicks.waiting(WAIT_SECONDS):
                    self.clicks.taken(click.id)
                    self.arrived.put(click)
            except httpx.HTTPError as error:
                logger.warning(f"The owner's clicks were not read: {error!r}")
                time.sleep(RETRY_SECONDS)

    def react(self, seconds: float) -> None:
        shown = self.workbench.shown
        if shown is None:
            time.sleep(seconds)
            return
        deadline = time.monotonic() + seconds
        while True:
            try:
                click = self.arrived.get(timeout=max(deadline - time.monotonic(), 0))
            except Empty:
                return
            self.handle(click, shown)

    def handle(self, click: Click, shown: dict[str, Held]) -> None:
        logger.info(f"The owner clicked {click.component} on {click.surface}")
        try:
            reply = self.answer(click, shown)
        except Exception as error:
            logger.opt(exception=error).error(f"The click on {click.component} of {click.surface} failed: {error!r}")
            reply = FAILED.format(error=error)
        if reply is not None:
            self.clicks.reply(click, reply)

    def answer(self, click: Click, shown: dict[str, Held]) -> str | None:
        key = click.surface.removeprefix(ITEM)
        if not click.surface.startswith(ITEM) or key not in shown:
            return GONE
        kept = shown[key]
        if kept.thread not in self.workbench.inbox.threads.known:
            return GONE
        reply = self.pressed(kept, self.workbench.current(kept), click.component)
        self.workbench.refresh(kept)
        return reply

    def pressed(self, kept: Held, item: Item, component: str) -> str | None:
        phase = item.status.phase
        if component == WORK and phase in WORK_LABELS:
            return self.begin(kept.thread, OWNER_REQUEST, WORK_AGAIN)
        if component == CHECK and phase == OWNER:
            return self.begin(kept.thread, VERIFY, CHECK_AGAIN)
        if component == WORK and phase == WORKING:
            return RUNNING
        if component == DISMISS and phase in WORK_LABELS:
            self.workbench.inbox.dismiss(kept.thread)
            return None
        for proposal in item.proposals:
            if component == proposal_button(proposal):
                self.approve(proposal.id)
                return None
            if component == deny_button(proposal):
                self.deny(proposal.id)
                return None
        return STALE.format(line=item.status.line)

    def begin(self, thread: str, source: str, lead: str) -> str | None:
        inbox, sessions = self.workbench.inbox, self.workbench.sessions
        if not inbox.pending(thread):
            inbox.again(thread, source, lead)
        sessions.prefer(thread)
        if (until := sessions.paused()) is not None:
            return PAUSED.format(until=until)
        sessions.step()
        return None if sessions.working_on(thread) else NEXT
