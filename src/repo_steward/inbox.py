from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from loguru import logger

from repo_steward.digest import Digest
from repo_steward.discord import Channel, posted_at
from repo_steward.notes import OPENED_MARK
from repo_steward.state import ALERT, OWNER_REQUEST, Request, load_state, new_id, save_state
from repo_steward.threads import FOLLOW_UP, Threads, title

QUEUED = "⏳ Queued: the maintainer is busy and starts on this as soon as it is free."
STATE_FILE = "inbox.json"
REPLIES_STAY = timedelta(days=1)
OUTAGE = "🚨 {text}"
ALERT_REQUEST = (
    "Find and fix the cause of this Bugsink issue; its short id opens the title. "
    "It is done once Bugsink resolves it: an alert of a server project when its signal clears, "
    "any issue once a merged pull request names it.\n\n"
)


class Inbox:
    def __init__(self, folder: Path, commands: Callable[[str], str | None], channel: Channel, digest: Digest) -> None:
        self.commands = commands
        self.channel = channel
        self.digest = digest
        self.path = folder / STATE_FILE
        self.state = load_state(self.path)
        self.threads = Threads(self.state.threads, self.save, channel, digest)
        self.told: set[str] = set()

    def save(self) -> None:
        save_state(self.path, self.state)

    # a message of the owner in their channel: a command is answered at once, anything else gets a thread
    def ask(self, message: str, text: str) -> None:
        if (answer := self.commands(text)) is not None:
            self.state.replies.append(self.channel.reply(message, answer))
            self.save()
            return
        self.request(self.channel.thread(message, title(text)), text)

    # a message of the owner in a Discord thread continues its work, or starts new work there once it is settled
    def follow(self, discord: str, text: str) -> None:
        thread = self.threads.of(discord)
        if thread is None:
            self.request(discord, text)
            return
        self.threads.said(thread, text)
        self.queue(self.threads.again(thread, OWNER_REQUEST, FOLLOW_UP))

    def request(self, discord: str, text: str) -> None:
        thread = new_id()
        self.threads.open(thread, text, False, discord)
        self.queue(Request(OWNER_REQUEST, thread, thread, text))

    def notice(self, text: str) -> None:
        self.digest.add(None, text)

    # an outage is told at once, in a thread of its own; any other alert only in the digest
    def pick_up(self, thread: str, text: str, outage: bool) -> None:
        discord = self.channel.thread(self.channel.post(OUTAGE.format(text=text)), title(text)) if outage else None
        self.threads.open(thread, text, True, discord)
        self.queue(Request(ALERT, thread, thread, ALERT_REQUEST + text))

    def forget(self, thread: str) -> None:
        self.state.pending = [request for request in self.state.pending if request.thread != thread]
        self.threads.remove(thread)
        self.save()

    def pending(self, thread: str) -> bool:
        return any(request.thread == thread for request in self.state.pending)

    # after the digest a thread with nothing left goes, and so does an answer to a command a day old: no request of
    # the thread waits, it is no open alert or paused plan,
    # and no pull request of it waits for its merge
    def settle(self) -> None:
        stopped = {stop.thread for stop in self.state.plans.stopped}
        for thread, kept in list(self.threads.known.items()):
            waiting = bool(kept.notes) and kept.notes[-1].text.startswith(OPENED_MARK)
            if not (self.pending(thread) or kept.alert or thread in stopped or waiting):
                self.threads.remove(thread)
        for reply in [reply for reply in self.state.replies if posted_at(reply) < datetime.now(UTC) - REPLIES_STAY]:
            self.channel.delete(reply)
            self.state.replies.remove(reply)
            self.save()

    def resume(self, thread: str, note: str) -> None:
        if self.pending(thread):
            return
        kept = self.threads.known[thread]
        source, text = (ALERT, ALERT_REQUEST + kept.text) if kept.alert else (OWNER_REQUEST, kept.text)
        self.queue(Request(source, new_id(), thread, text + note))

    def queue(self, request: Request) -> None:
        if self.state.pending:
            self.queued(request)
        self.state.pending.append(request)
        self.save()
        logger.info(f"Request {request.message} of thread {request.thread} queued: {request.text}")

    def queued(self, request: Request) -> None:
        if request.source == ALERT or request.message in self.told:
            return
        self.threads.note(request.thread, QUEUED)
        self.told.add(request.message)
