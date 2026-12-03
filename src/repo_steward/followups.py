from collections.abc import Callable
from dataclasses import dataclass

from repo_steward.interface.lifecycle import DONE_MARK, OPENED_NOTE, OWNER_NOTE, REASON_LENGTH, RETRY_NOTE
from repo_steward.state import VERIFY, Request
from repo_steward.threads import Threads

NO_SUMMARY = "The run ended without a summary."
TWICE = "{reason}, twice in a row"
AGAIN = "\n\nThe last run of this work ended with: {reason}. Try again."


@dataclass(slots=True, frozen=True)
class Outcome:
    pull_requests: tuple[str, ...]
    dropped: tuple[str, ...]
    summary: str | None


def result(outcome: Outcome) -> str:
    said = NO_SUMMARY if outcome.summary is None else outcome.summary.strip()
    if outcome.pull_requests:
        return "\n".join([*(OPENED_NOTE.format(url=url) for url in outcome.pull_requests), said])
    return said if said.startswith(DONE_MARK) else OWNER_NOTE.format(reason=said)


class Followups:
    def __init__(self, threads: Threads, resume: Callable[[str, str], None], resolve: Callable[[str], None]) -> None:
        self.threads = threads
        self.resume = resume
        self.resolve = resolve
        self.retried: set[str] = set()

    def settle(self, request: Request, outcome: Outcome) -> None:
        if outcome.dropped and not outcome.pull_requests:
            self.retry(request.thread, outcome.dropped[0])
            return
        self.retried.discard(request.thread)
        said = result(outcome)
        self.threads.note(request.thread, said)
        if request.source == VERIFY and said.startswith(DONE_MARK):
            self.resolve(request.thread)

    # shortcut: the retried threads are kept in memory, so a restart allows one more automatic retry
    def retry(self, thread: str, reason: str) -> None:
        shown = reason[:REASON_LENGTH]
        if thread in self.retried:
            self.retried.discard(thread)
            self.threads.note(thread, OWNER_NOTE.format(reason=TWICE.format(reason=shown)))
            return
        self.retried.add(thread)
        self.threads.note(thread, RETRY_NOTE.format(reason=shown))
        self.resume(thread, AGAIN.format(reason=reason))
