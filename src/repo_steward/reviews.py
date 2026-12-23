import json
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from repo_steward.config import Review
from repo_steward.github import close_pull, comment, delete_branch, pull_diff, pull_files
from repo_steward.inbox import Inbox
from repo_steward.state import loaded, saved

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
HELD_FILE = "held.json"
# a headline, a few short lines, the one step; the angle brackets keep Discord from unfurling the link
HELD_MENTION = "🔐 [#{number}](<{url}>) waits for your merge\n{title}\nIt changes {paths}, and {reason}.\n👉 {step}"
HELD_STEP = "Merge or close it on GitHub."
SAYS_WHY = "Codex objects: its comment on the pull request says why"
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


# a held head and the owner's mention of it, which goes once the pull request merges, closes or moves on
@dataclass(slots=True, frozen=True)
class Held:
    head: str
    mention: str


def held_of(document: dict[str, Any]) -> dict[str, Held]:
    return {url: Held(**kept) for url, kept in document.items()}


# shortcut: verdicts and objected threads are kept in memory, so a restart reviews an unheld head once more
class Reviews:
    def __init__(self, inbox: Inbox, review: Review, token: str, folder: Path) -> None:
        self.inbox = inbox
        self.review = review
        self.token = token
        self.answers: dict[str, str | None] = {}
        self.path = folder / HELD_FILE
        self.held: dict[str, Held] = loaded(self.path, held_of, {})
        self.objected: set[str] = set()

    def passed(self, repository: str, pull: dict[str, Any], mine: bool, thread: str | None) -> bool:
        found = pull_files(self.token, repository, pull["number"])
        paths = ", ".join(path for path in found if path.startswith(self.review.paths))
        if not paths:
            return True
        sha = pull["head"]["sha"]
        if pull["html_url"] in self.held and self.held[pull["html_url"]].head == sha:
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
        self.hold(pull, paths, UNREVIEWED if answer is None else SAYS_WHY)
        self.told(thread, note)
        return False

    def hold(self, pull: dict[str, Any], paths: str, reason: str) -> None:
        url, title = pull["html_url"], pull["title"]
        text = HELD_MENTION.format(
            number=pull["number"], url=url, title=title, paths=paths, reason=reason, step=HELD_STEP
        )
        logger.warning(f"{url} waits for the owner's merge: it changes {paths}, and {reason}")
        self.held[url] = Held(pull["head"]["sha"], self.inbox.channel.mention(text))
        self.save()

    # the open pull requests by their heads: a mention of one that merged, closed or moved on goes
    def prune(self, heads: dict[str, str]) -> None:
        for url, held in list(self.held.items()):
            if heads.get(url) != held.head:
                self.inbox.channel.delete(held.mention)
                del self.held[url]
                self.save()

    def save(self) -> None:
        saved(self.path, json.dumps({url: asdict(held) for url, held in self.held.items()}))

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
