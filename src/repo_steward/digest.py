import json
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from repo_steward.config import Discord
from repo_steward.discord import Channel
from repo_steward.environment import redacted
from repo_steward.notes import ANSWER_MARKS, DONE_MARK
from repo_steward.state import loaded, saved

DIGEST_FILE = "digest.json"
LONGEST_LINE = 140
LONGEST_SUBJECT = 60
MERGED, FIXED, DECIDED, OPEN = "Merged", "Fixed", "Decided", "Open"
TITLE = "📋 Digest · {day:%A %d %B}"
QUIET = "A quiet day: nothing merged, fixed or decided, and nothing is open."
COLOUR = 0x5865F2
# Discord's limits of one embed
LONGEST_FIELD, LONGEST_EMBED, MOST_FIELDS = 1024, 6000, 25
ISSUE_PARTS = " · "
MARKS = re.compile("^(?:(?:" + "|".join(map(re.escape, ANSWER_MARKS)) + r")\s*)+")
COMMIT_TYPE = re.compile(r"^\w+(?:\([^)]*\))?!?: ")

Sections = dict[str, list[str]]


@dataclass(slots=True)
class Day:
    posted: str | None
    # one line a subject in each section: its newest outcome
    lines: dict[str, dict[str, str]]
    # the last digest's messages, deleted when the next one posts
    messages: list[str]


def fresh(posted: str | None, messages: list[str]) -> Day:
    return Day(posted, {MERGED: {}, FIXED: {}, DECIDED: {}}, messages)


# repo-steward 0.7.1 kept each section as a list of lines: they go, and the day it last posted stays;
# 0.9 kept no messages
def day_of(document: dict[str, Any]) -> Day:
    if any(isinstance(found, list) for found in document["lines"].values()):
        return fresh(document["posted"], [])
    return Day(document["posted"], document["lines"], document.get("messages", []))


def clipped(line: str, longest: int) -> str:
    return line if len(line) <= longest else f"{line[: longest - 1]}…"


# a Bugsink subject, "SHORT-ID · level · Type: message", is told by its short id and its type
def brief(subject: str) -> str:
    if ISSUE_PARTS not in subject:
        return clipped(subject, LONGEST_SUBJECT)
    short_id, *_, what = subject.split(ISSUE_PARTS)
    return f"{short_id} {what.split(':')[0]}"


def facts(lines: dict[str, dict[str, str]], still_open: list[str]) -> Sections:
    found = {**{name: list(told.values()) for name, told in lines.items()}, OPEN: still_open}
    return {name: told for name, told in found.items() if told}


# a field holds 1024 characters, so a long section goes on in a field of the same name
def fields(sections: Sections) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for name, told in sections.items():
        value = ""
        for line in (clipped(f"- {line}", LONGEST_FIELD) for line in told):
            if value and len(value) + len(line) + 1 > LONGEST_FIELD:
                found.append({"name": name, "value": value})
                value = ""
            value = f"{value}\n{line}" if value else line
        found.append({"name": name, "value": value})
    return found


def embeds(day: date, found: list[dict[str, str]]) -> list[dict[str, Any]]:
    title = TITLE.format(day=day)
    if not found:
        return [{"title": title, "description": QUIET, "color": COLOUR}]
    parts: list[list[dict[str, str]]] = [[]]
    for field in found:
        size = len(title) + sum(len(kept["name"]) + len(kept["value"]) for kept in [*parts[-1], field])
        if parts[-1] and (size > LONGEST_EMBED or len(parts[-1]) == MOST_FIELDS):
            parts.append([])
        parts[-1].append(field)
    return [{"title": title, "color": COLOUR, "fields": part} for part in parts]


class Digest:
    """What the steward decided, merged and fixed since its last digest, posted once a day at the owner's hour."""

    def __init__(self, folder: Path, channel: Channel, settings: Discord) -> None:
        self.path = folder / DIGEST_FILE
        self.channel = channel
        self.zone = settings.time_zone
        self.hour = settings.digest_hour
        self.day = loaded(self.path, day_of, fresh(None, []))

    # a subject's outcome replaces its earlier one; steps on the way and Bugsink's comments are no outcome
    def add(self, subject: str | None, text: str) -> None:
        lines = text.strip().splitlines()
        if not lines or (subject is not None and not lines[0].startswith(ANSWER_MARKS)):
            return
        section = FIXED if lines[0].startswith(DONE_MARK) else DECIDED
        said = clipped(MARKS.sub("", lines[0]), LONGEST_LINE)
        key = said if subject is None else brief(subject)
        self.tell(key, section, said if subject is None else f"{key}: {said}")

    def merged(self, url: str, title: str) -> None:
        self.tell(
            url, MERGED, f"[#{url.rsplit('/', 1)[-1]}]({url}) {clipped(COMMIT_TYPE.sub('', title), LONGEST_LINE)}"
        )

    def tell(self, key: str, section: str, line: str) -> None:
        for told in self.day.lines.values():
            told.pop(key, None)
        self.day.lines[section][key] = redacted(line)
        self.save()

    # the summary model words the day's facts; a wording that fails gives back the facts themselves
    def poll(self, still_open: Callable[[], list[str]], worded: Callable[[Sections], Sections]) -> bool:
        local = datetime.now(UTC).astimezone(self.zone)
        if local.hour < self.hour or self.day.posted == local.date().isoformat():
            return False
        told = facts(self.day.lines, [clipped(redacted(line), LONGEST_LINE) for line in still_open()])
        # the last digest goes first, so a failed delete posts no second digest
        while self.day.messages:
            self.channel.delete(self.day.messages[0])
            del self.day.messages[0]
            self.save()
        shown = [self.channel.show(embed) for embed in embeds(local.date(), fields(worded(told) if told else told))]
        self.day = fresh(local.date().isoformat(), shown)
        self.save()
        return True

    def save(self) -> None:
        saved(self.path, json.dumps(asdict(self.day)))
