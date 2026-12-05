from repo_steward.backend import decision_url
from repo_steward.console.a2ui import Component, Surface, event_button, link_button, row, text
from repo_steward.console.display import DONE, NEEDS, WORKING
from repo_steward.console.interview import interview_parts
from repo_steward.console.items import OWNER, PULL_OPEN, WAITING, Item, asked, because, deny_button, proposal_button
from repo_steward.console.messages import actions, body, said
from repo_steward.console.times import Moment
from repo_steward.issues import HEADLINE
from repo_steward.proposals import Proposal

ITEM = "item-{thread}"
THREAD = "thread-{thread}"
SHOWN_PROPOSALS = 3
CHECK_LABEL = "Done, check again"
RETRY_LABEL = "Retry"
NOW_LABEL = "Work on it now"
AGAIN_LABEL = "Work on it again"
DISMISS_LABEL = "Dismiss"
SECTIONS = {OWNER: NEEDS, DONE: DONE}

Buttons = list[list[Component]]


def section(item: Item) -> str:
    return NEEDS if item.proposals or item.interview is not None else SECTIONS.get(item.status.phase, WORKING)


# an alert's title reads as words; its short id and level stay small beside the time
def title_of(item: Item) -> tuple[str, str | None]:
    found = HEADLINE.fullmatch(item.title)
    return (item.title, None) if found is None or not item.alert else (found["title"], found["id"])


def last_at(item: Item) -> str:
    return item.history[-1].at if item.history else item.opened


def header(item: Item, moment: Moment) -> list[Component]:
    title, small = title_of(item)
    shown = event_button("title", f"**{title}**", "borderless", "open", {"thread": item.thread})
    meta = moment.ago(last_at(item)) if small is None else f"{small} · {moment.ago(last_at(item))}"
    return [*shown, text("meta", meta, "caption")]


def pulls(item: Item) -> list[Component]:
    chips = [
        link_button(f"pull_{index}", f"PR #{pull.number} · {pull.title} · {pull.ci}", "borderless", pull.url)
        for index, pull in enumerate(item.pull_requests)
    ]
    return (
        [row("pulls", [chip[0]["id"] for chip in chips]), *(part for chip in chips for part in chip)] if chips else []
    )


def decision(backend: str, index: int, proposal: Proposal) -> tuple[list[Component], Buttons]:
    approve = link_button(f"approve_{index}", "Approve", "primary", decision_url(backend, proposal_button(proposal)))
    deny = link_button(f"deny_{index}", "Deny", "default", decision_url(backend, deny_button(proposal)))
    reason = because(proposal)
    return [
        text(f"ask_{index}", asked(proposal), "body"),
        *([] if reason is None else [text(f"because_{index}", reason, "body")]),
    ], [approve, deny]


def decided(index: int, parts: list[Component], pair: Buttons) -> list[Component]:
    return [
        *parts,
        row(f"decide_{index}", [button[0]["id"] for button in pair]),
        *(part for button in pair for part in button),
    ]


# each proposal asks with its reason; the last one's Approve and Deny become the message's own buttons
def decisions(item: Item, backend: str) -> tuple[list[Component], Buttons]:
    shown = [decision(backend, index, proposal) for index, proposal in enumerate(item.proposals[:SHOWN_PROPOSALS])]
    if not shown:
        return [], []
    *earlier, (last, pair) = shown
    return [
        *(part for index, (parts, buttons) in enumerate(earlier) for part in decided(index, parts, buttons)),
        *last,
    ], pair


# one button for the step the owner most likely takes, the others in the menu
def buttons(item: Item) -> tuple[Buttons, Buttons]:
    phase, context = item.status.phase, {"thread": item.thread}
    check = event_button("check", CHECK_LABEL, "primary", "check", context)
    dismiss = event_button("dismiss", DISMISS_LABEL, "borderless", "dismiss", context)
    if phase == OWNER:
        retry = event_button("work", RETRY_LABEL, "primary", "work", context)
        return ([check], [retry, dismiss]) if item.alert else ([retry], [check, dismiss])
    if phase == WAITING:
        return [event_button("work", NOW_LABEL, "primary", "work", context)], [dismiss]
    if phase == DONE:
        shown = event_button("dismiss", DISMISS_LABEL, "default", "dismiss", context)
        return [shown], [event_button("work", AGAIN_LABEL, "borderless", "work", context)]
    return [], []


def state(item: Item, backend: str) -> list[Component]:
    asked, pair = decisions(item, backend)
    shown, rest = buttons(item)
    # beside an approval the thread's own buttons wait in its menu
    if pair:
        shown, rest = pair, [*shown, *rest]
    return [*pulls(item), *asked, *interview_parts(item.interview)[0], *actions(shown, rest)]


# the status in a line, unless the question, the approval or the pull request chip below says it better
def status_parts(item: Item) -> list[Component]:
    if item.interview is not None or item.proposals or item.status.phase == PULL_OPEN:
        return []
    return said(item.status.line)


def item_card(item: Item, backend: str, moment: Moment) -> Surface:
    parts = [*header(item, moment), *status_parts(item), *state(item, backend)]
    return Surface(ITEM.format(thread=item.thread), tuple(body(parts)), interview_parts(item.interview)[1])


# below the thread's notes: its status when no note says it yet, and what the owner can do
def state_card(item: Item, backend: str) -> Surface:
    noted = bool(item.history) and item.history[-1].text == item.status.line
    below = state(item, backend)
    parts = [*([] if noted and below else status_parts(item)), *below]
    return Surface(THREAD.format(thread=item.thread), tuple(body(parts)), interview_parts(item.interview)[1])
