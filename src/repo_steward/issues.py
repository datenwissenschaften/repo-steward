import asyncio
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from loguru import logger

from repo_steward.bugsink import Bugsink, shortened
from repo_steward.discord import Channel, bot_id
from repo_steward.inbox import Inbox
from repo_steward.interface.cards import Comment, Item, PullRequest, Status, item_card
from repo_steward.interface.components import COMPONENTS_V2, note
from repo_steward.interface.lifecycle import FRESH, OWNER_NOTE, REGRESSED_NOTE, reason_of
from repo_steward.proposals import Proposal
from repo_steward.state import ALERT, REQUEST_TYPES, Request, issue_post, loaded, posted, saved
from repo_steward.threads import author_label

CHECK_EVERY = timedelta(minutes=2)
ISSUES_FILE = "board.json"
RELAYED_FILE = "relayed.json"
MIRROR_MARK = "Discord"
BUGSINK_MARK = "Bugsink"
COMMENTED = "manual_annotation"
REGRESSED = "regressed"
API_AUTHOR = "the Bugsink API"
OWNER_LABEL = "Owner"
MAINTAINER_LABEL = "Maintainer"
PROTOCOL_LEVEL = "error"
BACKLOG_LINE = 160
BACKLOG_START = "Older open Bugsink issues"
BACKLOG_HEADING = BACKLOG_START + ", last seen before {since}; each gets a card once it recurs:"
NOT_RESOLVED = "the check passed, but Bugsink did not resolve the issue: {error}"


@dataclass(slots=True, frozen=True)
class Issue:
    id: str
    short_id: str
    project: str
    title: str
    events: int
    first_seen: str
    last_seen: str
    level: str
    trace: str


@dataclass(slots=True)
class Shown:
    message: str
    mirrored: str
    short_id: str
    title: str
    level: str
    summary: str


@dataclass(slots=True)
class BoardState:
    since: str
    shown: dict[str, Shown]


def board_of(document: Any) -> BoardState:
    shown = {issue: Shown(**kept) for issue, kept in document["shown"].items()}
    return BoardState(since=document["since"], shown=shown)


def load_board(path: Path) -> BoardState:
    return loaded(path, board_of, BoardState(since=datetime.now(UTC).isoformat(), shown={}))


def load_relayed(path: Path) -> dict[str, int]:
    return loaded(path, lambda document: {str(issue): int(count) for issue, count in document.items()}, {})


def relayed(point: dict[str, Any]) -> str:
    author = API_AUTHOR if point["user_display_name"] is None else point["user_display_name"]
    return f"{BUGSINK_MARK} · {author}, {point['timestamp']}: {point['comment']}"


def recent(issue: dict[str, Any], since: str) -> bool:
    return datetime.fromisoformat(issue["last_seen"]) >= datetime.fromisoformat(since)


def backlog(issues: list[dict[str, Any]], since: str) -> str:
    lines = [f"- {issue['friendly_id']}: {issue['calculated_type']}"[:BACKLOG_LINE] for issue in issues]
    return "\n".join([BACKLOG_HEADING.format(since=since), *lines])


def plain_summary(issue: Issue) -> str:
    return f"{issue.events} events in {issue.project} since {issue.first_seen}, last at {issue.last_seen}."


def item_of(
    issue: str,
    shown: Shown,
    status: Status,
    history: tuple[Comment, ...],
    pulls: tuple[PullRequest, ...],
    proposals: tuple[Proposal, ...],
) -> Item:
    return Item(issue, status, shown.short_id, shown.title, shown.level, shown.summary, history, pulls, proposals)


# an issue of a server project is fixed on the server, so it never goes to a coding session
def card_issue(shown: dict[str, Shown], thread: str, server: tuple[str, ...]) -> str | None:
    found = (issue for issue, kept in shown.items() if kept.message == thread and not kept.short_id.startswith(server))
    return next(found, None)


def code_issue(shown: dict[str, Shown], server: tuple[str, ...], request: Request) -> str | None:
    return card_issue(shown, request.thread, server) if request.source == ALERT else None


def mirrored(message: dict[str, Any], owner: str, bot: str) -> str:
    return f"{MIRROR_MARK} · {author_label(message, owner, bot)}, {message['timestamp']}: {posted(message)}"


def listing(message: dict[str, Any], bot: str) -> bool:
    return message["author"]["id"] == bot and posted(message).startswith(BACKLOG_START)


class Backlog:
    def __init__(self, channel: Channel) -> None:
        self.channel = channel
        self.shown: str | None = None

    def poll(self, older: list[dict[str, Any]], since: str, messages: list[dict[str, Any]]) -> None:
        lists = [message["id"] for message in messages if listing(message, bot_id(self.channel.token))]
        text = backlog(older, since) if older else None
        kept = lists[-1] if lists and text is not None else None
        for message in lists:
            if message != kept:
                self.channel.delete(message)
        if text is None:
            self.shown = None
            return
        if kept is None:
            self.channel.post(text)
        elif self.shown != text:
            self.channel.edit(kept, note(text))
        self.shown = text


class Mirror:
    def __init__(
        self, bugsink: Bugsink, inbox: Inbox, shown: dict[str, Shown], path: Path, save: Callable[[], None]
    ) -> None:
        self.bugsink = bugsink
        self.inbox = inbox
        self.shown = shown
        self.path = path
        self.relayed = load_relayed(path)
        self.save = save

    def poll(self) -> None:
        self.mirror()
        self.relay()

    def mirror(self) -> None:
        active = self.inbox.channel.active_threads()
        for issue, shown in self.shown.items():
            last = active.get(shown.message, None)
            if last is None or int(last) <= int(shown.mirrored):
                continue
            for message in self.inbox.channel.inside(shown.message).after(shown.mirrored):
                if (
                    message["type"] in REQUEST_TYPES
                    and posted(message)
                    and not posted(message).startswith(BUGSINK_MARK)
                ):
                    asyncio.run(self.bugsink.comment(issue, mirrored(message, self.inbox.owner, self.inbox.bot())))
                shown.mirrored = message["id"]
            self.save()

    def relay(self) -> None:
        for issue, shown in self.shown.items():
            if shown.message not in self.inbox.state.threads:
                continue
            cursor = self.relayed.get(issue, 0)
            points = [point for point in asyncio.run(self.bugsink.history(issue)) if point["id"] > cursor]
            for point in points:
                if point["kind"] == COMMENTED and not point["comment"].startswith(MIRROR_MARK):
                    self.inbox.channel.inside(shown.message).post(relayed(point))
                self.relayed[issue] = point["id"]
        self.relayed = {issue: cursor for issue, cursor in self.relayed.items() if issue in self.shown}
        saved(self.path, json.dumps(self.relayed))


class IssueBoard:
    def __init__(
        self, bugsink: Bugsink, inbox: Inbox, summarise: Callable[[Issue], str], folder: Path, server: tuple[str, ...]
    ) -> None:
        self.bugsink = bugsink
        self.server = server
        self.inbox = inbox
        self.summarise = summarise
        self.path = folder / ISSUES_FILE
        self.state = load_board(self.path)
        self.shown = self.state.shown
        self.comments = Mirror(bugsink, inbox, self.shown, folder / RELAYED_FILE, self.save)
        self.backlog = Backlog(inbox.channel)
        self.due = datetime.now(UTC)

    def poll(self) -> None:
        now = datetime.now(UTC)
        if now < self.due:
            return
        self.due = now + CHECK_EVERY
        watched = {issue["id"]: (project, issue) for project, issue in asyncio.run(self.bugsink.watched())}
        for issue in self.shown.keys() - watched.keys():
            self.close(issue)
        messages = self.inbox.channel.recent()
        self.tidy(watched, messages)
        fresh = [issue for issue in watched.keys() - self.shown.keys() if recent(watched[issue][1], self.state.since)]
        for issue in fresh:
            self.show(asyncio.run(self.issue(*watched[issue])))
        older = [issue for _, issue in watched.values() if issue["id"] not in self.shown]
        self.backlog.poll(older, self.state.since, messages)
        self.comments.poll()

    def tidy(self, watched: dict[str, tuple[dict[str, Any], dict[str, Any]]], messages: list[dict[str, Any]]) -> None:
        posts: dict[str, list[str]] = {}
        cards: set[str] = set()
        for message in messages:
            if (short_id := issue_post(message, self.inbox.bot())) is not None:
                posts.setdefault(short_id, []).append(message["id"])
                if "flags" in message and message["flags"] & COMPONENTS_V2:
                    cards.add(message["id"])
        issues = {issue["friendly_id"]: issue["id"] for _, issue in watched.values()}
        for short_id, found in posts.items():
            if short_id in issues:
                self.keep_card(watched[issues[short_id]], [message for message in found if message in cards])
            kept = self.shown[issues[short_id]].message if short_id in issues else None
            for post in found:
                if post != kept:
                    self.inbox.channel.delete(post)
                    self.inbox.forget(post)
                    logger.info(f"Discord post {post} of Bugsink issue {short_id} is a stale copy and is deleted")

    def keep_card(self, watched: tuple[dict[str, Any], dict[str, Any]], cards: list[str]) -> None:
        issue = watched[1]["id"]
        if issue in self.shown and self.shown[issue].message in cards:
            return
        if cards:
            self.adopt(asyncio.run(self.issue(*watched)), cards[-1])
            return
        self.show(asyncio.run(self.issue(*watched)))

    def adopt(self, issue: Issue, message: str) -> None:
        self.shown[issue.id] = Shown(message, message, issue.short_id, issue.title, issue.level, plain_summary(issue))
        self.save()
        logger.info(f"Bugsink issue {issue.short_id} keeps its Discord post {message}")

    async def issue(self, project: dict[str, Any], issue: dict[str, Any]) -> Issue:
        newest = await self.bugsink.newest_event(issue["id"])
        return Issue(
            id=issue["id"],
            short_id=issue["friendly_id"],
            project=project["slug"],
            title=f"{issue['calculated_type']}: {issue['calculated_value']}",
            events=issue["digested_event_count"],
            first_seen=issue["first_seen"],
            last_seen=issue["last_seen"],
            level=newest["data"].get("level", PROTOCOL_LEVEL),
            trace=shortened(newest["stacktrace_md"]),
        )

    def show(self, issue: Issue) -> None:
        summary = self.summarise(issue)
        shown = Shown("", "", issue.short_id, issue.title, issue.level, summary)
        body = item_card(item_of(issue.id, shown, FRESH, (), (), ()))
        message = self.inbox.channel.send(body)
        shown.message = shown.mirrored = message
        self.shown[issue.id] = shown
        self.save()
        asyncio.run(self.bugsink.comment(issue.id, f"{MIRROR_MARK} · {MAINTAINER_LABEL}: {summary}"))
        self.inbox.pick_up(message, posted({"content": "", "embeds": [], **body}))
        if any(point["kind"] == REGRESSED for point in asyncio.run(self.bugsink.history(issue.id))):
            self.inbox.threads.note(message, REGRESSED_NOTE)
        logger.info(f"Bugsink issue {issue.short_id} is posted to Discord")

    def resolve(self, thread: str) -> None:
        issue = card_issue(self.shown, thread, self.server)
        if issue is None:
            return
        try:
            asyncio.run(self.bugsink.resolve(issue))
        except httpx.HTTPError as error:
            logger.warning(f"Bugsink issue {issue} passed its check but was not resolved: {error!r}")
            self.inbox.threads.note(thread, OWNER_NOTE.format(reason=NOT_RESOLVED.format(error=reason_of(str(error)))))
            return
        self.close(issue)

    def close(self, issue: str) -> None:
        message = self.shown.pop(issue).message
        self.inbox.channel.delete(message)
        self.inbox.forget(message)
        self.save()
        logger.info(f"Bugsink issue {issue} is resolved, so its post and thread are deleted")

    def save(self) -> None:
        saved(self.path, json.dumps(asdict(self.state)))
