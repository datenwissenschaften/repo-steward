import json
from dataclasses import asdict, dataclass
from pathlib import Path

from repo_steward.state import saved

ENABLE = "enable"
SUFFIX = ".json"


@dataclass(slots=True, frozen=True)
class Proposal:
    id: str
    thread: str
    host: str
    words: tuple[str, ...]
    reason: str


def read(path: Path) -> Proposal:
    kept = json.loads(path.read_text(encoding="utf-8"))
    return Proposal(kept["id"], kept["thread"], kept["host"], tuple(kept["words"]), kept["reason"])


# a decision on another thread may take the proposal between listing and reading it
def present(path: Path) -> Proposal | None:
    try:
        return read(path)
    except FileNotFoundError:
        return None


class Proposals:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder

    def add(self, proposal: Proposal) -> None:
        saved(self.folder / f"{proposal.id}{SUFFIX}", json.dumps(asdict(proposal)))

    def all(self) -> list[Proposal]:
        return [found for path in sorted(self.folder.glob(f"*{SUFFIX}")) if (found := present(path)) is not None]

    def of(self, thread: str) -> tuple[Proposal, ...]:
        return tuple(proposal for proposal in self.all() if proposal.thread == thread)

    def read(self, proposal: str) -> Proposal | None:
        return present(self.folder / f"{proposal}{SUFFIX}")

    def take(self, proposal: str) -> Proposal | None:
        taken = self.read(proposal)
        if taken is not None:
            (self.folder / f"{proposal}{SUFFIX}").unlink()
        return taken

    def keep(self, threads: set[str]) -> None:
        for proposal in self.all():
            if proposal.thread not in threads:
                self.take(proposal.id)
