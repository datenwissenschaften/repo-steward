from datetime import UTC, datetime, timedelta
from typing import Any

from loguru import logger

from repo_steward.config import QuietWindows, Repository
from repo_steward.console.lifecycle import BUGSINK_CONFIRMS, CONFLICT_NOTE, MERGED_NOTE, RED_NOTE
from repo_steward.enablings import NEEDS_ENABLE, enabling
from repo_steward.github import (
    CI_FAILED,
    CI_PASSED,
    PULL_URL,
    ci_state,
    close_pull,
    delete_branch,
    failure_logs,
    file_at,
    merge,
    mergeable,
    open_pulls,
    own,
    pull_files,
    workflow_runs,
)
from repo_steward.inbox import Inbox
from repo_steward.proposals import Proposals

CHECK_EVERY = timedelta(minutes=2)
OWNER_MERGE_NOTE = "🧑 {url} needs the owner's merge: it changes {paths}"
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
        table: str | None,
        quiet: QuietWindows,
        token: str,
        proposals: Proposals,
    ) -> None:
        self.inbox = inbox
        self.proposals = proposals
        self.repository = repository
        self.table = table
        self.quiet = quiet
        self.token = token
        self.due = datetime.now(UTC)
        self.failed: set[str] = set()
        self.held: set[str] = set()
        self.told: set[tuple[str, str]] = set()

    def poll(self) -> None:
        now = datetime.now(UTC)
        if now < self.due:
            return
        self.due = now + CHECK_EVERY
        threads = pull_threads(self.inbox)
        for pull in open_pulls(self.token, self.repository.name):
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
        if state != CI_PASSED or self.quiet.blocks(now) or self.owners(repository, pull, thread):
            return
        if (merged := merge(self.token, repository, pull)) is None:
            logger.warning(f"GitHub refused to merge {pull['html_url']}; the next check reads why")
            return
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.success(f"{pull['html_url']} merged after its CI passed")
        if thread is None:
            return
        waits = BUGSINK_CONFIRMS if self.inbox.threads.known[thread].alert else ""
        self.inbox.threads.note(thread, MERGED_NOTE.format(url=pull["html_url"]) + waits)
        if self.table is None:
            return
        before, after = (file_at(self.token, repository, self.table, ref) for ref in (pull["base"]["sha"], merged))
        if (proposal := enabling(thread, merged, before, after)) is not None:
            self.proposals.add(proposal)
            self.inbox.threads.note(thread, NEEDS_ENABLE.format(verbs=proposal.reason, hosts=proposal.host))

    # shortcut: the held heads are kept in memory, so a restart tells the thread once more
    def owners(self, repository: str, pull: dict[str, Any], thread: str | None) -> bool:
        found = pull_files(self.token, repository, pull["number"])
        paths = [path for path in found if path.startswith(self.repository.owner_paths)]
        if not paths:
            return False
        if pull["head"]["sha"] not in self.held:
            self.held.add(pull["head"]["sha"])
            note = OWNER_MERGE_NOTE.format(url=pull["html_url"], paths=", ".join(paths))
            logger.info(note)
            if thread is not None:
                self.inbox.threads.note(thread, note)
        return True

    def conflicted(self, repository: str, pull: dict[str, Any], mine: bool, thread: str | None) -> None:
        if not mine or thread is None:
            self.waits(pull, CONFLICTS)
            return
        self.inbox.threads.note(thread, CONFLICT_NOTE.format(url=pull["html_url"]))
        self.inbox.resume(thread, START_AGAIN.format(url=pull["html_url"]))
        close_pull(self.token, repository, pull["number"])
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.info(f"{pull['html_url']} conflicts with main, so thread {thread} starts again from the current main")

    # shortcut: what the console was told is kept in memory, so a restart tells it once more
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
