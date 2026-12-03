from dataclasses import dataclass

from repo_steward.proposals import ENABLE, Proposal
from repo_steward.state import Note

WAITING = "waiting"
WORKING = "working"
PULL_OPEN = "pull_open"
MERGED = "merged"
OWNER = "owner"
DONE = "done"
WORK_LABELS = {WAITING: "Work on it now", OWNER: "Work on it again", DONE: "Work on it again"}
APPROVE = "approve"
DENY = "deny"
REASON_LENGTH = 300


@dataclass(slots=True, frozen=True)
class PullRequest:
    url: str
    title: str
    ci: str
    merged_at: str | None

    @property
    def number(self) -> str:
        return self.url.rsplit("/", 1)[-1]


@dataclass(slots=True, frozen=True)
class Status:
    phase: str
    line: str
    pull: PullRequest | None


@dataclass(slots=True, frozen=True)
class Item:
    thread: str
    status: Status
    title: str
    summary: str
    history: tuple[Note, ...]
    pull_requests: tuple[PullRequest, ...]
    proposals: tuple[Proposal, ...]


# the backend names its decisions as these components: approve_<id>, deny_<id> and enable_<commit>
def proposal_button(proposal: Proposal) -> str:
    return f"{ENABLE}_{proposal.words[1]}" if proposal.words[0] == ENABLE else f"{APPROVE}_{proposal.id}"


def deny_button(proposal: Proposal) -> str:
    return f"{DENY}_{proposal.id}"


def asked(proposal: Proposal) -> str:
    if proposal.words[0] == ENABLE:
        return f"🧑 Needs you: enable {proposal.reason} on {proposal.host}"
    step = f"`{' '.join(proposal.words)}`, because {proposal.reason[:REASON_LENGTH]}"
    return f"🧑 Needs you on {proposal.host}: {step}"
