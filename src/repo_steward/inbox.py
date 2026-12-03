from collections.abc import Callable
from functools import partial
from pathlib import Path

import httpx
from loguru import logger

from repo_steward.discord import Channel, bot_id
from repo_steward.state import (
    ALERT,
    OWNER_REQUEST,
    VERIFY,
    Request,
    asked,
    issue_post,
    load_state,
    posted,
    request_text,
    save_state,
)
from repo_steward.threads import Threads

QUEUED = "⏳ Queued: the maintainer is busy and starts on this as soon as it is free."
UNREADABLE = "I cannot read this message. The bot needs the Message Content intent."
STATE_FILE = "sessions.json"
THREAD_CREATED = 18
POLLED = "Every poll step was answered"
ALERT_REQUEST = (
    "Find and fix the cause of this Bugsink issue from the maintainer channel; its short id opens the title. "
    "Its post goes once Bugsink resolves it: an alert of a server project when its signal clears, "
    "any issue once a merged pull request names it.\n\n"
)


class Inbox:
    def __init__(self, channel: Channel, owner: str, folder: Path, commands: Callable[[str], str | None]) -> None:
        self.channel = channel
        self.owner = owner
        self.commands = commands
        self.path = folder / STATE_FILE
        self.state = load_state(self.path)
        self.threads = Threads(channel, owner, self.state.threads)
        self.told: set[str] = set()

    def bot(self) -> str:
        return bot_id(self.channel.token)

    def poll(self) -> None:
        for message in self.channel.after(self.state.after):
            if asked(message, self.owner):
                self.take(message["id"], request_text(message))
            self.state.after = message["id"]
        recent = self.channel.recent()
        for message in recent:
            if message["type"] == THREAD_CREATED:
                self.channel.delete(message["id"])
            elif issue_post(message, self.bot()) is not None and message["id"] not in self.threads.known:
                self.pick_up(message["id"], posted(message))
        for request in self.threads.replies():
            self.queue(request)
        self.threads.prune(recent)
        save_state(self.path, self.state)

    def pick_up(self, message: str, text: str) -> None:
        self.threads.open(message, text, True)
        self.queue(Request(ALERT, message, message, ALERT_REQUEST + text))

    def take(self, message: str, text: str) -> None:
        if not text:
            self.channel.reply(message, UNREADABLE)
            return
        if (answer := self.commands(text)) is not None:
            self.channel.reply(message, answer)
            return
        self.threads.open(message, text, False)
        self.queue(Request(OWNER_REQUEST, message, message, text))

    def forget(self, message: str) -> None:
        self.state.pending = [
            request for request in self.state.pending if message not in (request.message, request.thread)
        ]
        self.threads.remove(message)
        save_state(self.path, self.state)

    def dismiss(self, message: str) -> None:
        self.channel.delete(message)
        self.forget(message)
        logger.info(f"The owner dismissed Discord message {message}, so it and its thread are deleted")

    def pending(self, thread: str) -> bool:
        return any(request.thread == thread for request in self.state.pending)

    def checking(self, thread: str) -> bool:
        return any(request.thread == thread and request.source == VERIFY for request in self.state.pending)

    def resume(self, thread: str, note: str) -> None:
        if self.pending(thread):
            return
        kept = self.threads.known[thread]
        source, text = (ALERT, ALERT_REQUEST + kept.text) if kept.alert else (OWNER_REQUEST, kept.text)
        self.queue(Request(source, thread, thread, text + note))

    def again(self, thread: str, source: str, lead: str) -> None:
        self.queue(self.threads.again(thread, source, lead))

    def queue(self, request: Request) -> None:
        if self.state.pending:
            self.queued(request)
        self.state.pending.append(request)
        logger.info(f"Discord request {request.message} queued: {request.text}")

    def queued(self, request: Request) -> None:
        if request.source == ALERT or request.message in self.told:
            return
        self.threads.note(request.thread, QUEUED)
        self.told.add(request.message)


def answered(step: Callable[[], None]) -> bool:
    try:
        step()
    except httpx.HTTPError as error:
        logger.warning(f"A poll was not answered: {error!r}")
        return False
    return True


def polled_once(steps: tuple[Callable[[], None], ...], react: Callable[[float], None]) -> bool:
    answers: list[bool] = []
    for step in steps:
        answers.append(answered(step))
        answered(partial(react, 0))
    return all(answers)


def listen(steps: tuple[Callable[[], None], ...], react: Callable[[float], None], seconds: int) -> None:
    polled = False
    while True:
        if polled_once(steps, react) and not polled:
            logger.success(POLLED)
            polled = True
        answered(partial(react, seconds))
