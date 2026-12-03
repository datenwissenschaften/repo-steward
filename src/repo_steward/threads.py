from typing import Any

from loguru import logger

from repo_steward.discord import Channel, bot_id
from repo_steward.interface.brief import brief
from repo_steward.state import OWNER_REQUEST, REQUEST_TYPES, Request, Thread, asked, posted

FOLLOW_UP = "Continue the work of this Discord thread with the owner's newest message.\n\nThe post that started it:\n"
WORK_AGAIN = (
    "The owner pressed Work on it again: pick this Discord thread up where it stopped.\n\nThe post that started it:\n"
)
CHECK_AGAIN = (
    "The owner says the task is done: verify the result (re-run the failing check or read). Start the answer with ✅ "
    "only when it really passed, and the maintainer resolves the issue; otherwise say in one line what is still "
    "missing.\n\nThe post that started it:\n"
)
HISTORY = "\n\nThe thread so far, oldest first:\n"
OWNER_LABEL = "Owner"
MAINTAINER_LABEL = "Maintainer"
OTHER_LABEL = "Someone else"


def author_label(message: dict[str, Any], owner: str, bot: str) -> str:
    author = message["author"]["id"]
    return OWNER_LABEL if author == owner else MAINTAINER_LABEL if author == bot else OTHER_LABEL


def history(lead: str, thread: Thread, messages: list[dict[str, Any]], owner: str, bot: str) -> str:
    said = [
        f"{author_label(message, owner, bot)}: {posted(message)}"
        for message in messages
        if message["type"] in REQUEST_TYPES
    ]
    return lead + thread.text + HISTORY + "\n\n".join(said)


def changed(known: dict[str, Thread], active: dict[str, str | None]) -> dict[str, str]:
    return {
        thread: last
        for thread, last in active.items()
        if thread in known and last is not None and int(last) > int(known[thread].cursor)
    }


class Threads:
    def __init__(self, channel: Channel, owner: str, known: dict[str, Thread]) -> None:
        self.channel = channel
        self.owner = owner
        self.known = known

    def bot(self) -> str:
        return bot_id(self.channel.token)

    def open(self, message: str, text: str, alert: bool) -> None:
        self.channel.thread(message, text.splitlines()[0])
        self.known[message] = Thread(alert=alert, text=text, cursor=message)

    def note(self, thread: str, text: str) -> None:
        self.channel.inside(thread).post(brief(text))

    def replies(self) -> list[Request]:
        found: list[Request] = []
        for thread, last in changed(self.known, self.channel.active_threads()).items():
            messages = self.channel.inside(thread).recent()
            cursor = int(self.known[thread].cursor)
            for index, message in enumerate(messages):
                if int(message["id"]) > cursor and asked(message, self.owner):
                    text = history(FOLLOW_UP, self.known[thread], messages[: index + 1], self.owner, self.bot())
                    found.append(Request(OWNER_REQUEST, message["id"], thread, text))
            self.known[thread].cursor = messages[-1]["id"] if messages else last
        return found

    def again(self, thread: str, source: str, lead: str) -> Request:
        messages = self.channel.inside(thread).recent()
        return Request(source, thread, thread, history(lead, self.known[thread], messages, self.owner, self.bot()))

    def remove(self, thread: str) -> None:
        if thread not in self.known:
            return
        del self.known[thread]
        self.channel.inside(thread).remove()
        logger.info(f"Discord thread {thread} is deleted")

    # shortcut: a thread older than the newest page of the channel keeps its thread; page further back if they pile up
    def prune(self, recent: list[dict[str, Any]]) -> None:
        if not recent:
            return
        present = {message["id"] for message in recent}
        oldest = min(int(message["id"]) for message in recent)
        closed = [thread for thread in self.known if thread not in present and int(thread) >= oldest]
        for thread in closed:
            self.remove(thread)
