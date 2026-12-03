from datetime import datetime

from repo_steward.github import PULL_CLOSED, PULL_MERGED
from repo_steward.interface.cards import (
    DONE,
    MERGED,
    OWNER,
    PULL_OPEN,
    WAITING,
    WORKING,
    Comment,
    PullRequest,
    Status,
)
from repo_steward.threads import MAINTAINER_LABEL

WORKING_NOTE = "🔧 Working on it"
OPENED_NOTE = "🔀 Opened {url}"
MERGED_NOTE = "🔀 Merged {url}"
BUGSINK_CONFIRMS = ", waiting for Bugsink to confirm"
RED_NOTE = "⚠️ CI red on {url}: {runs}"
RETRY_NOTE = "⚠️ {reason}; queued again"
REGRESSED_NOTE = "♻️ Regressed: Bugsink saw it again after it was resolved"
PAUSED_NOTE = "⏸️ Paused for the usage limit until {until:%d %b %H:%M} UTC"
OWNER_NOTE = "🧑 Needs the owner: {reason}"
CHECKING_NOTE = "🔎 Checking…"
DENIED_NOTE = "🧑 Denied by the owner: `{step}` on {host}, so it never runs"
QUEUED_LINE = f"{WORKING_NOTE} · queued"
NO_CHANGE = "the last run made no change"
CLOSED = "PR #{number} was closed without a merge"
DONE_MARK = "✅"
MARKS = ("🔧", "🔀", "⚠️", "♻️", "⏸️", "🧑", DONE_MARK)
REASONS = ("⚠️", "♻️")
PULL_MARKS = ("🔀",)
OWNER_MARK = "🧑"
SHOWN_TIME = "%d %b %H:%M UTC"
REASON_LENGTH = 200
FRESH = Status(WAITING, QUEUED_LINE, None)


def reason_of(summary: str | None) -> str:
    return NO_CHANGE if not summary else summary.strip().split("\n")[0].split(". ")[0][:REASON_LENGTH]


def last_note(history: tuple[Comment, ...]) -> str | None:
    notes = [said.text for said in history if said.author == MAINTAINER_LABEL and said.text.startswith(MARKS)]
    return notes[-1] if notes else None


def waiting(note: str | None, paused_until: datetime | None) -> Status:
    line = QUEUED_LINE if paused_until is None else PAUSED_NOTE.format(until=paused_until)
    return Status(WAITING, f"{line} · {note}" if note is not None and note.startswith(REASONS) else line, None)


def pulled(pull: PullRequest, issue: bool) -> Status:
    if pull.ci == PULL_CLOSED:
        return Status(OWNER, OWNER_NOTE.format(reason=CLOSED.format(number=pull.number)), None)
    if pull.ci != PULL_MERGED or pull.merged_at is None:
        return Status(PULL_OPEN, f"🔀 PR #{pull.number} · {pull.ci}", pull)
    at = datetime.fromisoformat(pull.merged_at).strftime(SHOWN_TIME)
    line = f"🕒 Fix merged at {at}{BUGSINK_CONFIRMS}" if issue else f"🔀 PR #{pull.number} merged at {at}"
    return Status(MERGED, line, None)


def settled(note: str | None, pulls: tuple[PullRequest, ...], issue: bool) -> Status:
    if note is not None and note.startswith(OWNER_MARK):
        return Status(OWNER, note, None)
    if note is not None and note.startswith(DONE_MARK):
        return Status(DONE, note, None)
    if pulls and (note is None or note.startswith(PULL_MARKS)):
        return pulled(pulls[-1], issue)
    return Status(OWNER, OWNER_NOTE.format(reason=NO_CHANGE), None)


def status(
    running: bool,
    pending: bool,
    checking: bool,
    paused_until: datetime | None,
    history: tuple[Comment, ...],
    pulls: tuple[PullRequest, ...],
    issue: bool,
) -> Status:
    if checking:
        return Status(WORKING, CHECKING_NOTE, None)
    if running:
        return Status(WORKING, WORKING_NOTE, None)
    if pending:
        return waiting(last_note(history), paused_until)
    return settled(last_note(history), pulls, issue)
