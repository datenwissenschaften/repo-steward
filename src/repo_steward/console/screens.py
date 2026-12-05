from datetime import datetime
from typing import Any

from repo_steward.console.a2ui import Component, Surface, bound, event_button, field, menu, row, text
from repo_steward.console.brief import headline_of
from repo_steward.console.display import DONE, MAINTAINER, NEEDS, REPLIES, WORKING, Entry
from repo_steward.console.messages import actions, body, said, told
from repo_steward.console.times import Moment
from repo_steward.state import Note, PlanWork

COMPOSE = "compose"
PLAN = "plan"
LIMIT = "limit"
BACKLOG = "backlog"
NOTICE = "notice"
SAID = "said-{index}"
DRAFT = "/draft"
PAUSE = "pause plans"
RESUME = "resume plans"
PAUSED = "⏸️ Plans are paused."
WORKING_PLAN = "📋 {plan}: {step}"
LIMITED = "⏸️ Sessions wait for the usage limit"
LIMITED_WHY = "They start again at {until}."

Message = tuple[Surface, Entry]


# the input at the bottom of the conversation: the shortcut chips and an open form above it, plan commands in its menu
def compose(shortcuts: list[Component], data: dict[str, Any], paused: bool) -> Surface:
    send = event_button("send", "Send", "primary", "ask", {"text": bound(DRAFT)})
    command = RESUME if paused else PAUSE
    toggle = menu([event_button(command.split()[0], command.capitalize(), "borderless", "command", {"text": command})])
    composer = [
        row("composer", ["draft", "send", toggle[0]["id"]]),
        field("draft", "Ask the maintainer", DRAFT, "longText"),
    ]
    return Surface(COMPOSE, tuple(body([*shortcuts, *composer, *send, *toggle])), {"draft": "", **data})


def message(id: str, parts: list[Component], section: str) -> Message:
    return Surface(id, tuple(body(parts)), {}), Entry(id, section, MAINTAINER)


def step_of(work: PlanWork) -> str:
    return "" if work.step is None else work.step.splitlines()[0]


# plan news as messages: paused plans wait for the owner, a working step and a usage limit run on their own
def plans(work: PlanWork, limited: datetime | None, moment: Moment) -> list[Message]:
    found: list[Message] = []
    if work.paused:
        resume = event_button("resume", "Resume plans", "primary", "command", {"text": RESUME})
        found.append(message(PLAN, [*told(PAUSED, None, None), *actions([resume], [])], NEEDS))
    elif work.plan is not None:
        line = WORKING_PLAN.format(plan=work.plan, step=step_of(work))
        headline = headline_of(line)
        whole = None if headline == line and work.step == step_of(work) else work.step
        found.append(message(PLAN, told(headline, None, whole), WORKING))
    if limited is not None:
        found.append(message(LIMIT, told(LIMITED, LIMITED_WHY.format(until=moment.until(limited)), None), WORKING))
    return found


def backlog(listed: str) -> Message:
    return message(BACKLOG, said(listed), DONE)


# the steward's short answers, such as a command's, oldest first above the input
def replies(notices: list[Note], moment: Moment) -> list[Message]:
    return [
        message(SAID.format(index=index), [text("meta", moment.ago(kept.at), "caption"), *said(kept.text)], REPLIES)
        for index, kept in enumerate(notices)
    ]


def notice(said_text: str) -> Surface:
    return Surface(NOTICE, (text("root", said_text, "body"),), {})
