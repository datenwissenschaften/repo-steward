import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

from repo_steward.config import Discord
from repo_steward.discord import LONGEST_MESSAGE, Channel
from repo_steward.notes import DONE_MARK, MERGED_MARK, UNDER_WAY
from repo_steward.state import loaded, saved

DIGEST_FILE = "digest.json"
LONGEST_LINE = 200
MERGED, FIXED, DECIDED, OPEN = "Merged", "Fixed", "Decided", "Open"
HEADING = "📋 **Digest** · {day:%A %d %B}"
QUIET = "A quiet day: nothing merged, fixed or decided, and nothing is open."


@dataclass(slots=True)
class Day:
    posted: str | None
    lines: dict[str, list[str]]


def fresh(posted: str | None) -> Day:
    return Day(posted, {MERGED: [], FIXED: [], DECIDED: []})


def section_of(line: str) -> str:
    if line.startswith(MERGED_MARK):
        return MERGED
    return FIXED if line.startswith(DONE_MARK) else DECIDED


def clipped(line: str) -> str:
    return line if len(line) <= LONGEST_LINE else f"{line[: LONGEST_LINE - 1]}…"


def written(day: date, lines: dict[str, list[str]], still_open: list[str]) -> str:
    sections = {**lines, OPEN: still_open}
    told = [f"**{name}**\n" + "\n".join(f"- {line}" for line in found) for name, found in sections.items() if found]
    return "\n\n".join([HEADING.format(day=day), *(told or [QUIET])])


# Discord takes 2000 characters a message, so a long digest goes out in parts that end at a line
def parts(text: str) -> list[str]:
    found = [""]
    for line in text.splitlines():
        if len(found[-1]) + len(line) + 1 > LONGEST_MESSAGE:
            found.append("")
        found[-1] = f"{found[-1]}\n{line}" if found[-1] else line
    return found


class Digest:
    """What the steward decided, merged and fixed since its last digest, posted once a day at the owner's hour."""

    def __init__(self, folder: Path, channel: Channel, settings: Discord) -> None:
        self.path = folder / DIGEST_FILE
        self.channel = channel
        self.zone = settings.time_zone
        self.hour = settings.digest_hour
        self.day = loaded(self.path, lambda document: Day(**document), fresh(None))

    def add(self, subject: str | None, text: str) -> None:
        lines = text.strip().splitlines()
        if not lines or lines[0].startswith(UNDER_WAY):
            return
        line = lines[0] if subject is None else f"{subject}: {lines[0]}"
        self.day.lines[section_of(lines[0])].append(clipped(line))
        self.save()

    def poll(self, still_open: Callable[[], list[str]]) -> bool:
        local = datetime.now(UTC).astimezone(self.zone)
        if local.hour < self.hour or self.day.posted == local.date().isoformat():
            return False
        for part in parts(written(local.date(), self.day.lines, [clipped(line) for line in still_open()])):
            self.channel.post(part)
        self.day = fresh(local.date().isoformat())
        self.save()
        return True

    def save(self) -> None:
        saved(self.path, json.dumps(asdict(self.day)))
