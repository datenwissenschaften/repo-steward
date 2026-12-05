from dataclasses import dataclass

from repo_steward.interviews import Interview
from repo_steward.proposals import ENABLE, Proposal
from repo_steward.state import Note

WAITING = "waiting"
WORKING = "working"
PULL_OPEN = "pull_open"
MERGED = "merged"
OWNER = "owner"
DONE = "done"
# the phases in which the owner may start the work again or dismiss the thread
WORKABLE = (WAITING, OWNER, DONE)
APPROVE = "approve"
DENY = "deny"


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
    alert: bool
    opened: str
    status: Status
    title: str
    summary: str
    history: tuple[Note, ...]
    pull_requests: tuple[PullRequest, ...]
    proposals: tuple[Proposal, ...]
    interview: Interview | None


# the backend names its decisions as these components: approve_<id>, deny_<id> and enable_<commit>
def proposal_button(proposal: Proposal) -> str:
    return f"{ENABLE}_{proposal.words[1]}" if proposal.words[0] == ENABLE else f"{APPROVE}_{proposal.id}"


def deny_button(proposal: Proposal) -> str:
    return f"{DENY}_{proposal.id}"


# the question in one line; the proposal's reason is its why
def asked(proposal: Proposal) -> str:
    if proposal.words[0] == ENABLE:
        return f"🧑 Enable {proposal.reason} on {proposal.host}?"
    return f"🧑 Run `{' '.join(proposal.words)}` on {proposal.host}?"


def because(proposal: Proposal) -> str | None:
    return None if proposal.words[0] == ENABLE else proposal.reason
