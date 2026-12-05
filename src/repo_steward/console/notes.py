from repo_steward.console.a2ui import Surface, bound, event_button, field, row, text
from repo_steward.console.cards import state_card, title_of
from repo_steward.console.display import MAINTAINER, NOTES, OWNER, SERVICE, STATE, Entry, View
from repo_steward.console.items import Item
from repo_steward.console.messages import body, said
from repo_steward.console.times import Moment
from repo_steward.interviews import Asked, asks
from repo_steward.threads import OWNER_LABEL

NOTE = "note-{index}"
COMPOSE = "compose"
REPLY = "/reply"
NAMES = {OWNER: "You", MAINTAINER: "Maintainer", SERVICE: "Bugsink"}


def note(index: int, author: str, said_text: str, at: str, moment: Moment) -> tuple[Surface, Entry]:
    parts = [text("meta", f"{NAMES[author]} · {moment.ago(at)}", "caption"), *said(said_text)]
    surface = Surface(NOTE.format(index=index), tuple(body(parts)), {})
    return surface, Entry(surface.id, NOTES, author)


# the request or alert that opened the thread, then every note, oldest first
def notes(item: Item, moment: Moment) -> list[tuple[Surface, Entry]]:
    opening = "\n".join([title_of(item)[0], item.summary])
    found = [note(0, SERVICE if item.alert else OWNER, opening, item.opened, moment)]
    # an open interview asks in the card below, so its question note waits until the interview is over
    asking = None if item.interview is None else asks(Asked(questions=item.interview.questions))
    for index, kept in enumerate(item.history, start=1):
        if kept.text == asking:
            continue
        found.append(note(index, OWNER if kept.author == OWNER_LABEL else MAINTAINER, kept.text, kept.at, moment))
    return found


def reply_box(item: Item) -> Surface:
    send = event_button("send", "Send", "primary", "reply", {"thread": item.thread, "text": bound(REPLY)})
    parts = [row("composer", ["reply", "send"]), field("reply", "Reply in this thread", REPLY, "longText"), *send]
    return Surface(COMPOSE, tuple(body(parts)), {"reply": ""})


def thread_view(item: Item, backend: str, moment: Moment) -> View:
    shown = notes(item, moment)
    state = state_card(item, backend)
    surfaces = (*(surface for surface, _ in shown), state, reply_box(item))
    return View(surfaces, (*(entry for _, entry in shown), Entry(state.id, STATE, MAINTAINER)))
