from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from repo_steward.config import QuietWindows, Repository
from repo_steward.github import (
    CI_FAILED,
    CI_PASSED,
    PULL_URL,
    ci_state,
    close_pull,
    delete_branch,
    failure_logs,
    merge,
    mergeable,
    open_pulls,
    own,
    workflow_runs,
)
from repo_steward.inbox import Inbox
from repo_steward.notes import BUGSINK_CONFIRMS, CONFLICT_NOTE, MERGED_NOTE, RED_NOTE
from repo_steward.reviews import Reviews

CHECK_EVERY = timedelta(minutes=2)
OTHER_WAITS = "🧑 {url} waits for its author: {reason}"
CONFLICTS = "it conflicts with main"
RED_REASON = "its CI failed: {runs}"
START_AGAIN = """

The pull request {url} of this work conflicts with main, which moved on since, so it was closed. Start again from
the current main: keep what main already has, it may already do part of this, and redo only what is still missing."""
WORK_AGAIN = """

The pull request {url} of this work failed CI: {runs}. Fix it. When the failure has nothing to do with the change,
for example a test run out of memory or a broken workflow, fix the tests or the CI setup instead.

The failed steps of its jobs:

{logs}"""


def failures(runs: list[dict[str, Any]]) -> str:
    return "; ".join(f"{run['name']} {run['html_url']}" for run in runs if run["conclusion"] == "failure")


def pull_threads(inbox: Inbox) -> dict[str, str]:
    return {
        f"https://github.com/{repository}/pull/{number}": thread
        for thread, kept in inbox.threads.known.items()
        for note in kept.notes
        for repository, number in PULL_URL.findall(note.text)
    }


class Merges:
    def __init__(
        self,
        inbox: Inbox,
        repository: Repository,
        quiet: QuietWindows,
        token: str,
        merged: Callable[[], None],
        reviews: Reviews | None,
    ) -> None:
        self.inbox = inbox
        self.repository = repository
        self.merged = merged
        self.quiet = quiet
        self.token = token
        self.due = datetime.now(UTC)
        self.failed: set[str] = set()
        self.reviews = reviews
        self.told: set[tuple[str, str]] = set()

    def poll(self) -> None:
        now = datetime.now(UTC)
        if now < self.due:
            return
        self.due = now + CHECK_EVERY
        threads = pull_threads(self.inbox)
        pulls = open_pulls(self.token, self.repository.name)
        if self.reviews is not None:
            self.reviews.prune({pull["html_url"]: pull["head"]["sha"] for pull in pulls})
        for pull in pulls:
            mine = own(pull, self.repository.branch_prefix)
            self.check(self.repository.name, pull, mine, threads.get(pull["html_url"]) if mine else None, now)

    def check(self, repository: str, pull: dict[str, Any], mine: bool, thread: str | None, now: datetime) -> None:
        if mergeable(self.token, repository, pull["number"]) is False:
            self.conflicted(repository, pull, mine, thread)
            return
        runs = workflow_runs(self.token, repository, pull["head"]["sha"])
        state = ci_state(runs)
        if state == CI_FAILED:
            if mine and thread is not None:
                self.work_again(repository, pull, runs, thread)
            else:
                self.waits(pull, RED_REASON.format(runs=failures(runs)))
            return
        if state != CI_PASSED or self.quiet.blocks(now):
            return
        if self.reviews is not None and not self.reviews.passed(repository, pull, mine, thread):
            return
        if merge(self.token, repository, pull) is None:
            logger.warning(f"GitHub refused to merge {pull['html_url']}; the next check reads why")
            return
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.success(f"{pull['html_url']} merged after its CI passed")
        self.merged()
        self.inbox.digest.merged(pull["html_url"], pull["title"])
        if thread is None:
            return
        waits = BUGSINK_CONFIRMS if self.inbox.threads.known[thread].alert else ""
        self.inbox.threads.note(thread, MERGED_NOTE.format(url=pull["html_url"]) + waits)

    def conflicted(self, repository: str, pull: dict[str, Any], mine: bool, thread: str | None) -> None:
        if not mine or thread is None:
            self.waits(pull, CONFLICTS)
            return
        self.inbox.threads.note(thread, CONFLICT_NOTE.format(url=pull["html_url"]))
        self.inbox.resume(thread, START_AGAIN.format(url=pull["html_url"]))
        close_pull(self.token, repository, pull["number"])
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.info(f"{pull['html_url']} conflicts with main, so thread {thread} starts again from the current main")

    # shortcut: what the digest was told is kept in memory, so a restart tells it once more
    def waits(self, pull: dict[str, Any], reason: str) -> None:
        if (pull["head"]["sha"], reason) in self.told:
            return
        self.told.add((pull["head"]["sha"], reason))
        note = OTHER_WAITS.format(url=pull["html_url"], reason=reason)
        logger.info(note)
        self.inbox.notice(note)

    # shortcut: the failed heads are kept in memory, so a restart works on a red pull request once more
    def work_again(self, repository: str, pull: dict[str, Any], runs: list[dict[str, Any]], thread: str) -> None:
        if pull["head"]["sha"] in self.failed:
            return
        logs = failure_logs(self.token, repository, runs)
        self.failed.add(pull["head"]["sha"])
        self.inbox.threads.note(thread, RED_NOTE.format(url=pull["html_url"], runs=failures(runs)))
        self.inbox.resume(thread, WORK_AGAIN.format(url=pull["html_url"], runs=failures(runs), logs=logs))
        close_pull(self.token, repository, pull["number"])
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.info(f"{pull['html_url']} failed CI, so thread {thread} is queued again")
