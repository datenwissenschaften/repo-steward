import re
from typing import Any

from repo_steward.discord import Channel, bot_id
from repo_steward.github import pull_state
from repo_steward.interface.cards import Comment, PullRequest
from repo_steward.state import REQUEST_TYPES, posted
from repo_steward.threads import author_label

PULL_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
ARCHIVED = "archived"


class Histories:
    def __init__(self, channel: Channel, owner: str, token: str) -> None:
        self.channel = channel
        self.owner = owner
        self.token = token
        self.read: dict[str, tuple[str, tuple[Comment, ...]]] = {}

    def refresh(self, threads: set[str], cards: set[str]) -> None:
        active = self.channel.active_threads()
        for thread in threads:
            last = active.get(thread, ARCHIVED)
            if last is None or (thread in self.read and self.read[thread][0] == last):
                continue
            messages = self.channel.inside(thread).recent()
            self.read[thread] = (
                last,
                tuple(self.comment(message) for message in messages if self.said(message, cards)),
            )
        for gone in self.read.keys() - threads:
            del self.read[gone]

    def said(self, message: dict[str, Any], cards: set[str]) -> bool:
        return message["type"] in REQUEST_TYPES and message["id"] not in cards and bool(posted(message))

    def comment(self, message: dict[str, Any]) -> Comment:
        return Comment(author_label(message, self.owner, bot_id(self.channel.token)), posted(message))

    def of(self, thread: str) -> tuple[Comment, ...]:
        return self.read[thread][1] if thread in self.read else ()

    def pulls(self, history: tuple[Comment, ...]) -> tuple[PullRequest, ...]:
        found = dict.fromkeys(match for said in history for match in PULL_URL.findall(said.text))
        return tuple(
            PullRequest(f"https://github.com/{repository}/pull/{number}", *pull_state(self.token, repository, number))
            for repository, number in found
        )
