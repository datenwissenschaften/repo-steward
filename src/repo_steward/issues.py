import asyncio
import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from loguru import logger

from repo_steward.bugsink import Bugsink, shortened
from repo_steward.console.lifecycle import OWNER_NOTE, REGRESSED_NOTE, reason_of
from repo_steward.inbox import Inbox
from repo_steward.state import ALERT, Request, loaded, new_id, saved

CHECK_EVERY = timedelta(minutes=2)
ISSUES_FILE = "issues.json"
RELAYED_FILE = "relayed.json"
MIRROR_MARK = "Console"
BUGSINK_MARK = "Bugsink"
COMMENTED = "manual_annotation"
REGRESSED = "regressed"
API_AUTHOR = "the Bugsink API"
MAINTAINER_LABEL = "Maintainer"
PROTOCOL_LEVEL = "error"
TITLE_LENGTH = 200
BACKLOG_LINE = 160
BACKLOG_HEADING = "Older open Bugsink issues, last seen before {since}; each gets a card once it recurs:"
NOT_RESOLVED = "The check passed, but Bugsink did not resolve the issue: {error}"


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
    thread: str
    mirrored: int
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


def backlog(issues: list[dict[str, Any]], since: str) -> str | None:
    lines = [f"- {issue['friendly_id']}: {issue['calculated_type']}"[:BACKLOG_LINE] for issue in issues]
    return "\n".join([BACKLOG_HEADING.format(since=since), *lines]) if lines else None


def plain_summary(issue: Issue) -> str:
    return f"{issue.events} events in {issue.project} since {issue.first_seen}, last at {issue.last_seen}."


def headline(issue: Issue) -> str:
    return f"{issue.short_id} · {issue.level} · {issue.title[:TITLE_LENGTH]}"


# the console shows an alert's title and keeps its short id and level small
HEADLINE = re.compile(r"^(?P<id>\S+ · \S+) · (?P<title>.+)$")


# an issue of a server project is fixed on the server, so it never goes to a coding session
def card_issue(shown: dict[str, Shown], thread: str, server: tuple[str, ...]) -> str | None:
    found = (issue for issue, kept in shown.items() if kept.thread == thread and not kept.short_id.startswith(server))
    return next(found, None)


def code_issue(shown: dict[str, Shown], server: tuple[str, ...], request: Request) -> str | None:
    return card_issue(shown, request.thread, server) if request.source == ALERT else None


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
        for issue, shown in self.shown.items():
            if shown.thread not in self.inbox.threads.known:
                continue
            notes = self.inbox.threads.known[shown.thread].notes
            for note in notes[shown.mirrored :]:
                if not note.text.startswith(BUGSINK_MARK):
                    comment = f"{MIRROR_MARK} · {note.author}, {note.at}: {note.text}"
                    asyncio.run(self.bugsink.comment(issue, comment))
                shown.mirrored += 1
                self.save()

    def relay(self) -> None:
        for issue, shown in self.shown.items():
            if shown.thread not in self.inbox.threads.known:
                continue
            cursor = self.relayed.get(issue, 0)
            points = [point for point in asyncio.run(self.bugsink.history(issue)) if point["id"] > cursor]
            for point in points:
                if point["kind"] == COMMENTED and not point["comment"].startswith(MIRROR_MARK):
                    self.inbox.threads.note(shown.thread, relayed(point))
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
        self.backlog: str | None = None
        self.due = datetime.now(UTC)

    def poll(self) -> None:
        now = datetime.now(UTC)
        if now < self.due:
            return
        self.due = now + CHECK_EVERY
        watched = {issue["id"]: (project, issue) for project, issue in asyncio.run(self.bugsink.watched())}
        for issue in self.shown.keys() - watched.keys():
            self.close(issue)
        fresh = [issue for issue in watched.keys() - self.shown.keys() if recent(watched[issue][1], self.state.since)]
        for issue in fresh:
            self.show(asyncio.run(self.issue(*watched[issue])))
        self.backlog = backlog(
            [issue for _, issue in watched.values() if issue["id"] not in self.shown], self.state.since
        )
        self.comments.poll()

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
        thread = new_id()
        self.shown[issue.id] = Shown(thread, 0, issue.short_id, issue.title, issue.level, summary)
        self.save()
        asyncio.run(self.bugsink.comment(issue.id, f"{MIRROR_MARK} · {MAINTAINER_LABEL}: {summary}"))
        self.inbox.pick_up(thread, f"{headline(issue)}\n{summary}")
        if any(point["kind"] == REGRESSED for point in asyncio.run(self.bugsink.history(issue.id))):
            self.inbox.threads.note(thread, REGRESSED_NOTE)
        logger.info(f"Bugsink issue {issue.short_id} has a card in the console")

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
        self.inbox.forget(self.shown.pop(issue).thread)
        self.save()
        logger.info(f"Bugsink issue {issue} is resolved, so its card and thread are deleted")

    def save(self) -> None:
        saved(self.path, json.dumps(asdict(self.state)))
