from collections.abc import Callable

from loguru import logger

from repo_steward.console.brief import brief, stripped
from repo_steward.environment import redacted
from repo_steward.state import Note, Request, Thread, new_id, stamp

FOLLOW_UP = "Continue the work of this thread with the owner's newest message.\n\nThe request that started it:\n"
WORK_AGAIN = (
    "The owner pressed Work on it again: pick this thread up where it stopped.\n\nThe request that started it:\n"
)
CHECK_AGAIN = (
    "The owner says the task is done: verify the result (re-run the failing check or read). Start the answer with ✅ "
    "only when it really passed, and the maintainer resolves the issue; otherwise say in one line what is still "
    "missing.\n\nThe request that started it:\n"
)
HISTORY = "\n\nThe thread so far, oldest first:\n"
OWNER_LABEL = "Owner"
MAINTAINER_LABEL = "Maintainer"
# the notes that answer the owner, ask for them or report a failure reach the phone
PUSHED = ("🧑", "✅", "🔀", "⚠️", "♻️")

Push = Callable[[str, str, str], None]


def title(text: str) -> str:
    return text.splitlines()[0]


# a push says what it is and, in one more line, why
def pushed_body(text: str) -> str:
    found = brief(text)
    return found.headline if found.why is None else f"{found.headline}\n{found.why}"


def history(lead: str, thread: Thread) -> str:
    said = [f"{note.author}: {note.text}" for note in thread.notes]
    return lead + thread.text + HISTORY + "\n\n".join(said)


class Threads:
    def __init__(self, known: dict[str, Thread], save: Callable[[], None], push: Push) -> None:
        self.known = known
        self.save = save
        self.push = push

    def open(self, thread: str, text: str, alert: bool, pushed: bool) -> None:
        shown = redacted(text)
        self.known[thread] = Thread(alert=alert, text=shown, opened=stamp(), notes=[])
        self.save()
        if pushed:
            self.push(thread, title(shown), pushed_body(shown))

    def note(self, thread: str, text: str) -> None:
        if thread not in self.known:
            logger.info(f"Thread {thread} is gone, so its note is dropped: {text}")
            return
        shown = stripped(redacted(text)).strip()
        self.known[thread].notes.append(Note(MAINTAINER_LABEL, shown, stamp()))
        self.save()
        if shown.startswith(PUSHED):
            self.push(thread, title(self.known[thread].text), pushed_body(shown))

    def said(self, thread: str, text: str) -> None:
        self.known[thread].notes.append(Note(OWNER_LABEL, text, stamp()))
        self.save()

    def again(self, thread: str, source: str, lead: str) -> Request:
        return Request(source, new_id(), thread, history(lead, self.known[thread]))

    def remove(self, thread: str) -> None:
        if thread not in self.known:
            return
        del self.known[thread]
        self.save()
        logger.info(f"Thread {thread} is deleted")
