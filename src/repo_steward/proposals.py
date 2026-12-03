import json
import secrets
from dataclasses import asdict, dataclass
from pathlib import Path

from repo_steward.state import saved

ID_BYTES = 4
ENABLE = "enable"
SUFFIX = ".json"


@dataclass(slots=True, frozen=True)
class Proposal:
    id: str
    thread: str
    host: str
    words: tuple[str, ...]
    reason: str


def new_id() -> str:
    return secrets.token_hex(ID_BYTES)


def read(path: Path) -> Proposal:
    kept = json.loads(path.read_text(encoding="utf-8"))
    return Proposal(kept["id"], kept["thread"], kept["host"], tuple(kept["words"]), kept["reason"])


class Proposals:
    def __init__(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder

    def add(self, proposal: Proposal) -> None:
        saved(self.folder / f"{proposal.id}{SUFFIX}", json.dumps(asdict(proposal)))

    def all(self) -> list[Proposal]:
        return [read(path) for path in sorted(self.folder.glob(f"*{SUFFIX}"))]

    def of(self, thread: str) -> tuple[Proposal, ...]:
        return tuple(proposal for proposal in self.all() if proposal.thread == thread)

    def read(self, proposal: str) -> Proposal | None:
        path = self.folder / f"{proposal}{SUFFIX}"
        return read(path) if path.is_file() else None

    def take(self, proposal: str) -> Proposal | None:
        taken = self.read(proposal)
        if taken is not None:
            (self.folder / f"{proposal}{SUFFIX}").unlink()
        return taken

    def keep(self, threads: set[str]) -> None:
        for proposal in self.all():
            if proposal.thread not in threads:
                self.take(proposal.id)
