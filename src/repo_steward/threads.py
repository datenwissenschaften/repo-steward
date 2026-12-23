import re
from collections.abc import Callable

from loguru import logger

from repo_steward.digest import Digest
from repo_steward.discord import Channel
from repo_steward.environment import WORKSPACE, redacted
from repo_steward.state import Note, Request, Thread, new_id, stamp

FOLLOW_UP = "Continue the work of this thread with the owner's newest message.\n\nThe request that started it:\n"
HISTORY = "\n\nThe thread so far, oldest first:\n"
OWNER_LABEL = "Owner"
MAINTAINER_LABEL = "Maintainer"
ROOT = re.escape(WORKSPACE.as_posix())
WORKSPACE_LINK = re.compile(rf"\[([^\]]+)\]\({ROOT}/[^)]*\)")
WORKSPACE_PATH = re.compile(rf" *\(`?{ROOT}/[^\s`)]*`?\)| *`?{ROOT}/[^\s`)]*`?")


def title(text: str) -> str:
    return text.splitlines()[0]


# the owner never opens the steward's workspace, so its paths go and their links keep the label
def stripped(text: str) -> str:
    return WORKSPACE_PATH.sub("", WORKSPACE_LINK.sub(r"\1", text))


def history(lead: str, thread: Thread) -> str:
    said = [f"{note.author}: {note.text}" for note in thread.notes]
    return lead + thread.text + HISTORY + "\n\n".join(said)


class Threads:
    def __init__(self, known: dict[str, Thread], save: Callable[[], None], channel: Channel, digest: Digest) -> None:
        self.known = known
        self.save = save
        self.channel = channel
        self.digest = digest

    def open(self, thread: str, text: str, alert: bool, discord: str | None) -> None:
        self.known[thread] = Thread(alert, redacted(text), stamp(), [], discord, [])
        self.save()

    # a note reaches the digest, and the owner's Discord thread at once when the thread has one
    def note(self, thread: str, text: str) -> None:
        if thread not in self.known:
            logger.info(f"Thread {thread} is gone, so its note is dropped: {text}")
            return
        kept = self.known[thread]
        shown = stripped(redacted(text)).strip()
        kept.notes.append(Note(MAINTAINER_LABEL, shown, stamp()))
        self.save()
        self.digest.add(title(kept.text), shown)
        if kept.discord is not None:
            self.channel.say(kept.discord, shown)

    def said(self, thread: str, text: str) -> None:
        self.known[thread].notes.append(Note(OWNER_LABEL, text, stamp()))
        self.save()

    def again(self, thread: str, source: str, lead: str) -> Request:
        return Request(source, new_id(), thread, history(lead, self.known[thread]))

    def mentioned(self, thread: str, message: str) -> None:
        if thread not in self.known:
            logger.info(f"Thread {thread} is gone, so its mention {message} stays")
            return
        self.known[thread].mentions.append(message)
        self.save()

    def of(self, discord: str) -> str | None:
        return next((thread for thread, kept in self.known.items() if kept.discord == discord), None)

    # its messages go first, so a failed delete leaves the thread to be removed again
    def remove(self, thread: str) -> None:
        if thread not in self.known:
            return
        kept = self.known[thread]
        for message in kept.mentions:
            self.channel.delete(message)
        # an alert's Discord thread starts on the steward's own message; one the owner wrote in keeps their words
        alert = kept.alert and kept.discord is not None and all(note.author != OWNER_LABEL for note in kept.notes)
        if alert and kept.discord is not None and self.channel.delete(kept.discord):
            self.channel.delete_thread(kept.discord)
        del self.known[thread]
        self.save()
        logger.info(f"Thread {thread} is deleted")
