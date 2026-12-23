import subprocess
from typing import Any

from loguru import logger

from repo_steward.config import Review
from repo_steward.escalations import escalated
from repo_steward.github import close_pull, comment, delete_branch, pull_diff, pull_files
from repo_steward.inbox import Inbox

APPROVE = "APPROVE"
OBJECT = "OBJECT"
REVIEW_SECONDS = 1800
ASK = """You review a pull request that an autonomous maintainer merges on its own once you approve. It changes paths
the repository guards: {paths}. Look for a real problem: a bug, a security hole, a weakened guard or a widened
permission. Answer APPROVE or OBJECT on the first line, then why in a few lines.

{diff}"""
VERDICT_NOTE = "🔍 Codex reviewed {url}, which changes {paths}:\n\n{answer}"
UNREVIEWED = "Codex could not review it"
OWNER_MERGE_NOTE = "🧑 {url} waits for the owner's merge: it changes {paths}, and {reason}"
OBJECTED = "Codex objects: {answer}"
FIX_AGAIN = """

Codex reviewed the pull request {url} of this work, because it changes {paths}, and objects:

{answer}

The pull request was closed. Do the work again from the current main and resolve the objection."""


def verdict(answer: str) -> str:
    return answer.split("\n", 1)[0].strip(" *.:")


def asked(command: tuple[str, ...], question: str) -> str | None:
    try:
        done = subprocess.run(
            command, input=question, capture_output=True, text=True, timeout=REVIEW_SECONDS, check=True
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.warning(f"The review did not run: {error!r}")
        return None
    answer = done.stdout.strip()
    return answer if verdict(answer) in (APPROVE, OBJECT) else None


# shortcut: verdicts, held heads and objected threads are kept in memory, so a restart reviews a head once more
class Reviews:
    def __init__(self, inbox: Inbox, review: Review, token: str) -> None:
        self.inbox = inbox
        self.review = review
        self.token = token
        self.answers: dict[str, str | None] = {}
        self.held: set[str] = set()
        self.objected: set[str] = set()

    def passed(self, repository: str, pull: dict[str, Any], mine: bool, thread: str | None) -> bool:
        found = pull_files(self.token, repository, pull["number"])
        paths = ", ".join(path for path in found if path.startswith(self.review.paths))
        if not paths:
            return True
        sha = pull["head"]["sha"]
        if sha in self.held:
            return False
        if sha not in self.answers:
            self.answers[sha] = self.asked(repository, pull, thread, paths)
        answer = self.answers[sha]
        if answer is not None and verdict(answer) == APPROVE:
            return True
        if answer is not None and mine and thread is not None and thread not in self.objected:
            self.fix(repository, pull, thread, paths, answer)
            return False
        reason = UNREVIEWED if answer is None else OBJECTED.format(answer=answer)
        note = OWNER_MERGE_NOTE.format(url=pull["html_url"], paths=paths, reason=reason)
        escalated(self.inbox.channel, "security", note)
        self.held.add(sha)
        self.told(thread, note)
        return False

    def asked(self, repository: str, pull: dict[str, Any], thread: str | None, paths: str) -> str | None:
        diff = pull_diff(self.token, repository, pull["number"])
        answer = asked(self.review.command, ASK.format(paths=paths, diff=diff))
        note = VERDICT_NOTE.format(url=pull["html_url"], paths=paths, answer=UNREVIEWED if answer is None else answer)
        comment(self.token, repository, pull["number"], note)
        self.told(thread, note)
        return answer

    def fix(self, repository: str, pull: dict[str, Any], thread: str, paths: str, answer: str) -> None:
        self.objected.add(thread)
        self.inbox.resume(thread, FIX_AGAIN.format(url=pull["html_url"], paths=paths, answer=answer))
        close_pull(self.token, repository, pull["number"])
        delete_branch(self.token, repository, pull["head"]["ref"])
        logger.info(f"Codex objects to {pull['html_url']}, so thread {thread} is queued again")

    def told(self, thread: str | None, note: str) -> None:
        if thread is None:
            self.inbox.notice(note)
            return
        self.inbox.threads.note(thread, note)
