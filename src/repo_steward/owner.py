import json
from dataclasses import asdict, dataclass
from pathlib import Path

from loguru import logger

from repo_steward.inbox import Inbox
from repo_steward.state import loaded, saved

CURSOR_FILE = "discord.json"


@dataclass(slots=True)
class Cursor:
    channel: str | None
    threads: dict[str, str]


def newer(last: str | None, seen: str | None) -> bool:
    return last is not None and (seen is None or int(last) > int(seen))


class OwnerMessages:
    """The owner's messages in their channel become requests, and those in a thread of it continue its work."""

    def __init__(self, folder: Path, inbox: Inbox) -> None:
        self.path = folder / CURSOR_FILE
        self.inbox = inbox
        self.channel = inbox.channel
        self.cursor = loaded(self.path, lambda document: Cursor(**document), Cursor(None, {}))

    def poll(self) -> None:
        if self.cursor.channel is None:
            self.start()
            return
        for message in self.channel.messages(self.channel.id, self.cursor.channel):
            self.cursor.channel = message["id"]
            self.save()
            if self.channel.from_owner(message):
                logger.info(f"The owner asks: {message['content']}")
                self.inbox.ask(message["id"], message["content"])
        active = self.channel.active_threads()
        for thread, last in active.items():
            if newer(last, self.cursor.threads.get(thread)):
                self.read(thread)
        self.cursor.threads = {thread: seen for thread, seen in self.cursor.threads.items() if thread in active}
        self.save()

    def read(self, thread: str) -> None:
        for message in self.channel.messages(thread, self.cursor.threads.get(thread, thread)):
            self.cursor.threads[thread] = message["id"]
            self.save()
            if self.channel.from_owner(message):
                logger.info(f"The owner writes in thread {thread}: {message['content']}")
                self.inbox.follow(thread, message["content"])

    # the first start reads on from the newest messages, so nothing the owner wrote before is asked again
    def start(self) -> None:
        newest = self.channel.messages(self.channel.id, None)
        threads = {thread: last for thread, last in self.channel.active_threads().items() if last is not None}
        self.cursor = Cursor(newest[-1]["id"] if newest else "0", threads)
        self.save()

    def save(self) -> None:
        saved(self.path, json.dumps(asdict(self.cursor)))
