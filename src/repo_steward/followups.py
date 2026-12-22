from collections.abc import Callable
from dataclasses import dataclass

from repo_steward.notes import ANSWER_MARKS, OPENED_NOTE, OWNER_NOTE, RETRY_NOTE
from repo_steward.state import Request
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
    return said if said.startswith(ANSWER_MARKS) else OWNER_NOTE.format(reason=said)


class Followups:
    def __init__(self, threads: Threads, resume: Callable[[str, str], None]) -> None:
        self.threads = threads
        self.resume = resume
        self.retried: set[str] = set()

    def settle(self, request: Request, outcome: Outcome) -> None:
        if outcome.dropped and not outcome.pull_requests:
            self.retry(request.thread, outcome.dropped[0])
            return
        self.retried.discard(request.thread)
        self.threads.note(request.thread, result(outcome))

    # shortcut: the retried threads are kept in memory, so a restart allows one more automatic retry
    def retry(self, thread: str, reason: str) -> None:
        if thread in self.retried:
            self.retried.discard(thread)
            self.threads.note(thread, OWNER_NOTE.format(reason=TWICE.format(reason=reason)))
            return
        self.retried.add(thread)
        self.threads.note(thread, RETRY_NOTE.format(reason=reason))
        self.resume(thread, AGAIN.format(reason=reason))
