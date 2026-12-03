from datetime import datetime

from repo_steward.backend import decision_url
from repo_steward.console.a2ui import (
    Component,
    Surface,
    bound,
    card,
    column,
    divider,
    event_button,
    field,
    link_button,
    row,
    text,
)
from repo_steward.console.brief import brief
from repo_steward.console.items import OWNER, WORK_LABELS, Item, asked, deny_button, proposal_button
from repo_steward.state import Note

ITEM = "item-{thread}"
THREAD = "thread-{thread}"
SHOWN_NOTES = 3
SHOWN_TIME = "%d %b %H:%M UTC"
SHOWN_PROPOSALS = 3
CHECK_LABEL = "Done, check again"
REPLY = "/reply"


def header(item: Item) -> list[Component]:
    parts = [text("title", f"**{item.title}**", "body"), text("status", brief(item.status.line), "caption")]
    return [*parts, text("summary", brief(item.summary), "body")] if item.summary else parts


def said(index: int, note: Note) -> Component:
    return text(
        f"note_{index}",
        f"**{note.author}** · {datetime.fromisoformat(note.at).strftime(SHOWN_TIME)}  \n{note.text}",
        "body",
    )


def told(item: Item) -> list[Note]:
    return [note for note in item.history if note.text != brief(item.status.line)]


# a card shows the latest distinct lines; the thread view shows every one
def recent(item: Item) -> list[Note]:
    return list({(note.author, note.text): note for note in told(item)}.values())[-SHOWN_NOTES:]


def notes(shown: list[Note]) -> list[Component]:
    return [divider("notes_divider"), *(said(index, note) for index, note in enumerate(shown))] if shown else []


def pulls(item: Item) -> list[Component]:
    return [
        part
        for index, pull in enumerate(item.pull_requests)
        for part in link_button(
            f"pull_{index}", f"PR #{pull.number} · {pull.title} · {pull.ci}", "borderless", pull.url
        )
    ]


def decisions(item: Item, backend: str) -> list[Component]:
    found: list[Component] = []
    for index, proposal in enumerate(item.proposals[:SHOWN_PROPOSALS]):
        approve = link_button(
            f"approve_{index}", "Approve", "primary", decision_url(backend, proposal_button(proposal))
        )
        deny = link_button(f"deny_{index}", "Deny", "default", decision_url(backend, deny_button(proposal)))
        buttons = row(f"decide_{index}", [approve[0]["id"], deny[0]["id"]])
        found += [text(f"ask_{index}", asked(proposal), "body"), buttons, *approve, *deny]
    return found


def controls(item: Item, opened: bool) -> list[Component]:
    phase, context = item.status.phase, {"thread": item.thread}
    buttons: list[Component] = [] if opened else event_button("open", "Open thread", "borderless", "open", context)
    if phase == OWNER:
        buttons += event_button("check", CHECK_LABEL, "default", "check", context)
    if phase in WORK_LABELS:
        buttons += event_button("work", WORK_LABELS[phase], "primary", "work", context)
        buttons += event_button("dismiss", "Dismiss", "borderless", "dismiss", context)
    return [row("controls", [button["id"] for button in buttons if button["component"] == "Button"]), *buttons]


def body(parts: list[Component]) -> list[Component]:
    shown = [part for part in parts if part["id"] in top_level(parts)]
    return [card("root", "body"), column("body", [part["id"] for part in shown]), *parts]


# a row's buttons and a button's label are children of their container, not of the card's column
def top_level(parts: list[Component]) -> set[str]:
    nested = {child for part in parts for child in part.get("children", [])}
    labels = {part["child"] for part in parts if part["component"] == "Button"}
    return {part["id"] for part in parts} - nested - labels


def item_card(item: Item, backend: str) -> Surface:
    parts = [*header(item), *notes(recent(item)), *pulls(item), *decisions(item, backend), *controls(item, False)]
    return Surface(ITEM.format(thread=item.thread), tuple(body(parts)), {})


def thread_view(item: Item, backend: str) -> Surface:
    reply = [field("reply", "Reply in this thread", REPLY, "longText")]
    send = event_button("send", "Send reply", "primary", "reply", {"thread": item.thread, "text": bound(REPLY)})
    parts = [*header(item), *notes(told(item)), *pulls(item), *decisions(item, backend), *controls(item, True)]
    return Surface(THREAD.format(thread=item.thread), tuple(body([*parts, *reply, *send])), {"reply": ""})
