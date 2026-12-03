import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import httpx
from loguru import logger

from repo_steward.inbox import Inbox
from repo_steward.interface.cards import Comment, Item, PullRequest, Status, item_card
from repo_steward.interface.histories import Histories
from repo_steward.interface.lifecycle import status
from repo_steward.issues import IssueBoard, Shown, item_of
from repo_steward.proposals import Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import loaded, saved

CARDS_FILE = "cards.json"


@dataclass(slots=True)
class Card:
    channel: str
    message: str
    shown: str


@dataclass(slots=True, frozen=True)
class Held:
    item: Item
    thread: str
    post: str | None


def load_cards(path: Path) -> dict[str, Card]:
    return loaded(path, lambda document: {item: Card(**kept) for item, kept in document.items()}, {})


def card_status(
    inbox: Inbox,
    sessions: Sessions,
    thread: str,
    issue: bool,
    history: tuple[Comment, ...],
    pulls: tuple[PullRequest, ...],
) -> Status:
    running, pending, checking = sessions.working_on(thread), inbox.pending(thread), inbox.checking(thread)
    return status(running, pending, checking, sessions.paused(), history, pulls, issue)


class Workbench:
    def __init__(
        self, inbox: Inbox, sessions: Sessions, issues: IssueBoard | None, token: str, proposals: Proposals
    ) -> None:
        self.inbox = inbox
        self.proposals = proposals
        self.sessions = sessions
        self.issues = issues
        self.histories = Histories(inbox.channel, inbox.owner, token)
        self.path = inbox.path.parent / CARDS_FILE
        self.cards = load_cards(self.path)
        self.shown: dict[str, Held] | None = None

    def poll(self) -> None:
        held = self.held()
        for kept in held:
            self.publish(kept, kept.item)
        self.shown = {kept.item.key: kept for kept in held}
        for gone in self.cards.keys() - self.shown.keys():
            del self.cards[gone]
        self.save()
        self.proposals.keep({kept.thread for kept in held})

    def held(self) -> list[Held]:
        threads = self.inbox.threads.known
        self.histories.refresh(set(threads), {card.message for card in self.cards.values()})
        issues: dict[str, Shown] = {} if self.issues is None else self.issues.shown
        posts = {shown.message: issue for issue, shown in issues.items()}
        found: list[Held] = []
        for thread, kept in threads.items():
            history = self.histories.of(thread)
            pulls, asks = self.histories.pulls(history), self.proposals.of(thread)
            if not kept.alert:
                shown = card_status(self.inbox, self.sessions, thread, False, history, pulls)
                title = kept.text.splitlines()[0]
                item = Item(thread, shown, None, title, None, kept.text, history, pulls, asks)
                found.append(Held(item, thread, None))
            elif thread in posts:
                shown = card_status(self.inbox, self.sessions, thread, True, history, pulls)
                issue = item_of(posts[thread], issues[posts[thread]], shown, history, pulls, asks)
                found.append(Held(issue, thread, thread))
        return found

    def current(self, kept: Held) -> Item:
        item = kept.item
        shown = card_status(
            self.inbox, self.sessions, kept.thread, kept.post is not None, item.history, item.pull_requests
        )
        return replace(item, status=shown, proposals=self.proposals.of(kept.thread))

    def refresh(self, kept: Held) -> None:
        if kept.thread in self.inbox.threads.known:
            self.publish(kept, self.current(kept))
            self.save()

    def publish(self, kept: Held, item: Item) -> None:
        body = item_card(item)
        shown = json.dumps(body, sort_keys=True)
        try:
            if item.key not in self.cards:
                where = self.inbox.channel.id if kept.post is not None else kept.thread
                message = kept.post if kept.post is not None else self.inbox.channel.inside(where).send(body)
                self.cards[item.key] = Card(where, message, "" if kept.post is not None else shown)
            known = self.cards[item.key]
            if known.shown != shown:
                self.inbox.channel.inside(known.channel).edit(known.message, body)
                known.shown = shown
        except httpx.HTTPStatusError as error:
            logger.warning(f"The card of {item.key} was not shown: {error!r} {error.response.text}")

    def save(self) -> None:
        saved(self.path, json.dumps({item: asdict(kept) for item, kept in self.cards.items()}))
