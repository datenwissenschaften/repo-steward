from dataclasses import dataclass

from repo_steward.interface.brief import brief
from repo_steward.interface.components import (
    DANGER,
    PRIMARY,
    SECONDARY,
    SUCCESS,
    Component,
    button,
    caption,
    card,
    divided,
    link,
    row,
    text,
)
from repo_steward.proposals import ENABLE, Proposal

ITEM = "item_"
WORK = "work"
DISMISS = "dismiss"
CHECK = "check"
CHECK_LABEL = "✅ Done — check again"
APPROVE = "approve"
DENY = "deny"
WAITING = "waiting"
WORKING = "working"
PULL_OPEN = "pull_open"
MERGED = "merged"
OWNER = "owner"
DONE = "done"
WORK_LABELS = {WAITING: "Work on it now", OWNER: "Work on it again", DONE: "Work on it again"}
SHOWN_COMMENTS = 3
SHOWN_PROPOSALS = 3
REASON_LENGTH = 300
TITLE_LENGTH = 200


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
class Comment:
    author: str
    text: str


@dataclass(slots=True, frozen=True)
class Status:
    phase: str
    line: str
    pull: PullRequest | None


@dataclass(slots=True, frozen=True)
class Item:
    key: str
    status: Status
    short_id: str | None
    title: str
    level: str | None
    summary: str
    history: tuple[Comment, ...]
    pull_requests: tuple[PullRequest, ...]
    proposals: tuple[Proposal, ...]

    @property
    def surface(self) -> str:
        return f"{ITEM}{self.key}"


def headline(item: Item) -> str:
    labels = [label for label in (item.short_id, item.level) if label is not None]
    return " · ".join([*labels, item.title[:TITLE_LENGTH]])


def proposal_button(proposal: Proposal) -> str:
    return f"{ENABLE}_{proposal.words[1]}" if proposal.words[0] == ENABLE else f"{APPROVE}_{proposal.id}"


def deny_button(proposal: Proposal) -> str:
    return f"{DENY}_{proposal.id}"


def asked(proposal: Proposal) -> str:
    if proposal.words[0] == ENABLE:
        return f"🧑 Needs you: enable {proposal.reason} on {proposal.host}"
    step = f"`{' '.join(proposal.words)}`, because {proposal.reason[:REASON_LENGTH]}"
    return f"🧑 Needs you on {proposal.host}: {step}"


def decision(item: Item, proposal: Proposal) -> list[Component]:
    approve = button(item.surface, proposal_button(proposal), "Approve", PRIMARY)
    return [text(asked(proposal)), *row([approve, button(item.surface, deny_button(proposal), "Deny", DANGER)])]


def controls(item: Item) -> list[Component]:
    phase, pull = item.status.phase, item.status.pull
    buttons: list[Component] = []
    if phase == OWNER:
        buttons.append(button(item.surface, CHECK, CHECK_LABEL, SUCCESS))
    if phase in WORK_LABELS:
        buttons.append(button(item.surface, WORK, WORK_LABELS[phase], PRIMARY))
        buttons.append(button(item.surface, DISMISS, "Dismiss", SECONDARY))
    if pull is not None:
        buttons.append(link(f"PR #{pull.number}", pull.url))
    return row(buttons)


def thread_lines(item: Item) -> list[str]:
    shown = [(comment.author, brief(comment.text)) for comment in item.history]
    unique = dict.fromkeys(f"**{author}:** {said}" for author, said in shown if said != brief(item.status.line))
    return list(unique)[-SHOWN_COMMENTS:]


def item_card(item: Item) -> Component:
    history = [text(line) for line in thread_lines(item)]
    pulls = [text(f"[{pull.title}]({pull.url}) · {pull.ci}") for pull in item.pull_requests]
    asks = [part for proposal in item.proposals[:SHOWN_PROPOSALS] for part in decision(item, proposal)]
    return card(
        [
            text(headline(item)),
            caption(brief(item.status.line)),
            text(brief(item.summary)),
            *divided(history),
            *divided(pulls),
            *divided(asks),
            *controls(item),
        ]
    )
