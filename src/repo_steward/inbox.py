from collections.abc import Callable
from pathlib import Path

from loguru import logger

from repo_steward.environment import redacted
from repo_steward.state import ALERT, OWNER_REQUEST, VERIFY, Note, Request, load_state, new_id, save_state, stamp
from repo_steward.threads import FOLLOW_UP, MAINTAINER_LABEL, Push, Threads

QUEUED = "⏳ Queued: the maintainer is busy and starts on this as soon as it is free."
STATE_FILE = "inbox.json"
SHOWN_NOTICES = 5
ALERT_REQUEST = (
    "Find and fix the cause of this Bugsink issue from the owner's console; its short id opens the title. "
    "Its card goes once Bugsink resolves it: an alert of a server project when its signal clears, "
    "any issue once a merged pull request names it.\n\n"
)


class Inbox:
    def __init__(self, folder: Path, commands: Callable[[str], str | None], push: Push) -> None:
        self.commands = commands
        self.path = folder / STATE_FILE
        self.state = load_state(self.path)
        self.threads = Threads(self.state.threads, self.save, push)
        self.told: set[str] = set()

    def save(self) -> None:
        save_state(self.path, self.state)

    def ask(self, text: str) -> None:
        if (answer := self.commands(text)) is not None:
            self.notice(answer)
            return
        thread = new_id()
        self.threads.open(thread, text, False, False)
        self.queue(Request(OWNER_REQUEST, thread, thread, text))

    def reply(self, thread: str, text: str) -> None:
        self.threads.said(thread, text)
        self.queue(self.threads.again(thread, OWNER_REQUEST, FOLLOW_UP))

    def notice(self, text: str) -> None:
        self.state.notices = [*self.state.notices, Note(MAINTAINER_LABEL, redacted(text), stamp())][-SHOWN_NOTICES:]
        self.save()

    def pick_up(self, thread: str, text: str) -> None:
        self.threads.open(thread, text, True, True)
        self.queue(Request(ALERT, thread, thread, ALERT_REQUEST + text))

    def forget(self, thread: str) -> None:
        self.state.pending = [request for request in self.state.pending if request.thread != thread]
        self.threads.remove(thread)
        self.save()

    def dismiss(self, thread: str) -> None:
        self.forget(thread)
        logger.info(f"The owner dismissed thread {thread}, so it and its requests are deleted")

    def pending(self, thread: str) -> bool:
        return any(request.thread == thread for request in self.state.pending)

    def checking(self, thread: str) -> bool:
        return any(request.thread == thread and request.source == VERIFY for request in self.state.pending)

    def resume(self, thread: str, note: str) -> None:
        if self.pending(thread):
            return
        kept = self.threads.known[thread]
        source, text = (ALERT, ALERT_REQUEST + kept.text) if kept.alert else (OWNER_REQUEST, kept.text)
        self.queue(Request(source, new_id(), thread, text + note))

    def again(self, thread: str, source: str, lead: str) -> None:
        self.queue(self.threads.again(thread, source, lead))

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
