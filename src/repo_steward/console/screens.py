from datetime import datetime
from typing import Any

from repo_steward.console.a2ui import Component, Surface, bound, card, column, event_button, field, row, text
from repo_steward.console.cards import body
from repo_steward.state import PlanWork

COMPOSE = "compose"
PLANS = "plans"
BACKLOG = "backlog"
NOTICE = "notice"
DRAFT = "/draft"
PAUSE = "pause plans"
RESUME = "resume plans"
LIMITED = "⏸️ Sessions pause for the usage limit until {until:%d %b %H:%M} UTC."
IDLE = "No plan step is open right now."
HELD = "⏸️ Plans are paused until you resume them."
WORKING = "📋 **{plan}**: {step}"
STOPPED = "Stopped after two failures: {names}. Send `work on <name>` to retry one."


# the shortcuts and an open form join the New request card, with the form's own data beside the draft
def compose(shortcuts: list[Component], data: dict[str, Any]) -> Surface:
    send = event_button("send", "Send", "primary", "ask", {"text": bound(DRAFT)})
    parts = [
        text("heading", "**New request**", "body"),
        field("draft", "What should the steward do?", DRAFT, "longText"),
        row("actions", ["send"]),
        *send,
        *shortcuts,
    ]
    return Surface(COMPOSE, tuple(body(parts)), {"draft": "", **data})


def plan_lines(work: PlanWork, limited: datetime | None) -> list[str]:
    lines = [HELD if work.paused else IDLE if work.plan is None else WORKING.format(plan=work.plan, step=step_of(work))]
    if work.stopped:
        lines.append(STOPPED.format(names=", ".join(work.stopped)))
    if limited is not None:
        lines.append(LIMITED.format(until=limited))
    return lines


def step_of(work: PlanWork) -> str:
    return "" if work.step is None else work.step.splitlines()[0]


def plans(work: PlanWork, limited: datetime | None, notices: list[str]) -> Surface:
    lines = [text(f"line_{index}", line, "body") for index, line in enumerate(plan_lines(work, limited))]
    said = [text(f"notice_{index}", notice, "caption") for index, notice in enumerate(reversed(notices))]
    command = RESUME if work.paused else PAUSE
    toggle = event_button("toggle", command.capitalize(), "default", "command", {"text": command})
    children = ["heading", *(part["id"] for part in [*lines, *said]), "actions"]
    parts = [card("root", "body"), column("body", children), text("heading", "**Plans**", "body"), *lines, *said]
    return Surface(PLANS, tuple([*parts, row("actions", ["toggle"]), *toggle]), {})


def backlog(listed: str) -> Surface:
    return Surface(BACKLOG, (card("root", "listed"), text("listed", listed, "body")), {})


def notice(told: str) -> Surface:
    return Surface(NOTICE, (text("root", told, "body"),), {})
