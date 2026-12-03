from collections.abc import Mapping
from dataclasses import dataclass, replace

from repo_steward.console.a2ui import Surface


@dataclass(slots=True, frozen=True)
class Screen:
    board: tuple[Surface, ...]
    threads: Mapping[str, Surface]
    notice: tuple[int, str]


class Display:
    """The surfaces the steward's loop renders and the console's streams read; each change swaps the whole screen."""

    def __init__(self) -> None:
        self.screen = Screen((), {}, (0, ""))

    def show(self, board: tuple[Surface, ...], threads: Mapping[str, Surface]) -> None:
        self.screen = replace(self.screen, board=board, threads=threads)

    def tell(self, text: str) -> None:
        self.screen = replace(self.screen, notice=(self.screen.notice[0] + 1, text))
