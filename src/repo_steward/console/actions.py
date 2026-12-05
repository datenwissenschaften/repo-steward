from collections.abc import Callable
from typing import Any

from loguru import logger

from repo_steward.config import SHORTCUT
from repo_steward.console.display import Display
from repo_steward.console.interview import ANSWER
from repo_steward.console.items import OWNER, WORKABLE, WORKING, deny_button, proposal_button
from repo_steward.console.shortcuts import FILL_IN
from repo_steward.console.workbench import Workbench
from repo_steward.proposals import Proposals
from repo_steward.state import OWNER_REQUEST, VERIFY
from repo_steward.threads import CHECK_AGAIN, WORK_AGAIN

GONE = "This card is gone: its item was dismissed or resolved."
STALE = "That button no longer applies. Now: {line}"
RUNNING = "Already working on it; the card shows how it ends."
NEXT = "Queued next: it starts as soon as the current session ends."
PAUSED = "Queued, but the sessions are paused for the usage limit until {until:%d %b %H:%M} UTC; it starts then."
EMPTY = "Write the request first."
UNKNOWN = "The console sent {name}, which the steward does not know."
UNDECIDED = "No proposal waits for {component} any more."
FAILED = "That did not work: {error!r}. It is logged and reported to Bugsink."
THREADED = ("work", "check", "dismiss", "reply")
SHORTCUTS = ("shortcut", "shortcut_send", "shortcut_close")


class Actions:
    """The owner's actions from the console, run on the steward's loop; each answers with a notice or nothing."""

    def __init__(
        self, workbench: Workbench, proposals: Proposals, decide: tuple[Callable[[str], None], Callable[[str], None]]
    ) -> None:
        self.workbench = workbench
        self.inbox = workbench.inbox
        self.sessions = workbench.sessions
        self.proposals = proposals
        self.approve, self.deny = decide

    def handle(self, display: Display, name: str, context: dict[str, Any]) -> None:
        logger.info(f"The owner sent {name} {context}")
        try:
            reply = self.answer(name, context)
        except Exception as error:
            logger.opt(exception=error).error(f"The owner's {name} failed: {error!r}")
            reply = FAILED.format(error=error)
        self.workbench.poll()
        if reply is not None:
            display.tell(reply)

    def answer(self, name: str, context: dict[str, Any]) -> str | None:
        if name in ("ask", "command"):
            return self.ask(str(context["text"]).strip())
        if name == "decided":
            return self.decided(str(context["component"]))
        if name in SHORTCUTS:
            return self.shortcut(name, int(context[SHORTCUT]), context)
        if name == ANSWER:
            return self.workbench.interviews.answer(
                str(context["interview"]), int(context["question"]), str(context[ANSWER])
            )
        if name not in THREADED:
            return UNKNOWN.format(name=name)
        thread = str(context["thread"])
        if thread not in self.inbox.threads.known:
            return GONE
        if name == "reply":
            return self.reply(thread, str(context["text"]).strip())
        return self.pressed(thread, name)

    def ask(self, text: str) -> str | None:
        if not text:
            return EMPTY
        self.inbox.ask(text)
        self.sessions.step()
        return None

    def shortcut(self, name: str, index: int, context: dict[str, Any]) -> str | None:
        shortcuts = self.workbench.shortcuts
        if name == "shortcut":
            shortcuts.press(index)
            return None
        if name == "shortcut_close":
            shortcuts.close(index)
            return None
        request = shortcuts.request(index, context)
        return FILL_IN if request is None else self.ask(request)

    def reply(self, thread: str, text: str) -> str | None:
        if not text:
            return EMPTY
        self.inbox.reply(thread, text)
        self.sessions.step()
        return None

    def pressed(self, thread: str, name: str) -> str | None:
        status = self.workbench.item(thread).status
        if name == "work" and status.phase in WORKABLE:
            return self.begin(thread, OWNER_REQUEST, WORK_AGAIN)
        if name == "check" and status.phase == OWNER:
            return self.begin(thread, VERIFY, CHECK_AGAIN)
        if name == "work" and status.phase == WORKING:
            return RUNNING
        if name == "dismiss" and status.phase in WORKABLE:
            self.inbox.dismiss(thread)
            return None
        return STALE.format(line=status.line)

    def begin(self, thread: str, source: str, lead: str) -> str | None:
        if not self.inbox.pending(thread):
            self.inbox.again(thread, source, lead)
        self.sessions.prefer(thread)
        if (until := self.sessions.paused()) is not None:
            return PAUSED.format(until=until)
        self.sessions.step()
        return None if self.sessions.working_on(thread) else NEXT

    # the backend sends the owner back with the component it decided; approving fetches its signature from there
    def decided(self, component: str) -> str | None:
        for proposal in self.proposals.all():
            if component == proposal_button(proposal):
                self.approve(proposal.id)
                return None
            if component == deny_button(proposal):
                self.deny(proposal.id)
                return None
        return UNDECIDED.format(component=component)
