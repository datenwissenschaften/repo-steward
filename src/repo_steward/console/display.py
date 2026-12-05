from collections.abc import Mapping
from dataclasses import dataclass, replace

from repo_steward.console.a2ui import Surface

# where a message sits: the board's three sections and its replies, or a thread's notes and its state
NEEDS = "needs"
WORKING = "working"
DONE = "done"
REPLIES = "replies"
NOTES = "notes"
STATE = "state"
MAINTAINER = "maintainer"
OWNER = "owner"
SERVICE = "service"


@dataclass(slots=True, frozen=True)
class Entry:
    surface: str
    section: str
    author: str


@dataclass(slots=True, frozen=True)
class Listed:
    thread: str
    title: str
    headline: str
    section: str
    ago: str


# a stream's surfaces and the order and place of its messages
@dataclass(slots=True, frozen=True)
class View:
    surfaces: tuple[Surface, ...]
    entries: tuple[Entry, ...]


@dataclass(slots=True, frozen=True)
class Screen:
    board: View
    threads: Mapping[str, View]
    listed: tuple[Listed, ...]
    notice: tuple[int, str]


class Display:
    """The surfaces the steward's loop renders and the console's streams read; each change swaps the whole screen."""

    def __init__(self) -> None:
        self.screen = Screen(View((), ()), {}, (), (0, ""))

    def show(self, board: View, threads: Mapping[str, View], listed: tuple[Listed, ...]) -> None:
        self.screen = replace(self.screen, board=board, threads=threads, listed=listed)

    def tell(self, text: str) -> None:
        self.screen = replace(self.screen, notice=(self.screen.notice[0] + 1, text))
