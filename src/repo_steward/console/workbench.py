from repo_steward.console import screens
from repo_steward.console.a2ui import Surface
from repo_steward.console.cards import item_card, thread_view
from repo_steward.console.display import Display
from repo_steward.console.items import Item, PullRequest, Status
from repo_steward.console.lifecycle import status
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.github import PULL_URL, pull_state
from repo_steward.inbox import Inbox
from repo_steward.issues import IssueBoard
from repo_steward.proposals import Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import Note


def pulls_in(token: str, history: tuple[Note, ...]) -> tuple[PullRequest, ...]:
    found = dict.fromkeys(match for note in history for match in PULL_URL.findall(note.text))
    return tuple(
        PullRequest(f"https://github.com/{repository}/pull/{number}", *pull_state(token, repository, number))
        for repository, number in found
    )


class Workbench:
    def __init__(
        self,
        inbox: Inbox,
        sessions: Sessions,
        issues: IssueBoard | None,
        proposals: Proposals,
        display: Display,
        where: tuple[str, str],
        shortcuts: Shortcuts,
    ) -> None:
        self.inbox = inbox
        self.sessions = sessions
        self.issues = issues
        self.proposals = proposals
        self.display = display
        self.token, self.backend = where
        self.shortcuts = shortcuts

    def poll(self) -> None:
        threads = self.inbox.threads.known
        self.proposals.keep(set(threads))
        items = sorted((self.item(thread) for thread in threads), key=lambda item: threads[item.thread].opened)
        self.display.show(self.board(items), {item.thread: thread_view(item, self.backend) for item in items})

    def board(self, items: list[Item]) -> tuple[Surface, ...]:
        notices = [notice.text for notice in self.inbox.state.notices]
        compose = screens.compose(*self.shortcuts.compose_parts())
        fixed = [compose, screens.plans(self.inbox.state.plans, self.sessions.paused(), notices)]
        if self.issues is not None and self.issues.backlog is not None:
            fixed.append(screens.backlog(self.issues.backlog))
        cards = (item_card(item, self.backend) for item in items)
        return (*fixed, *cards, *self.shortcuts.reports.values())

    def item(self, thread: str) -> Item:
        kept = self.inbox.threads.known[thread]
        history = tuple(kept.notes)
        pulls = pulls_in(self.token, history)
        title, _, summary = kept.text.partition("\n")
        return Item(
            thread,
            self.status(thread, kept.alert, history, pulls),
            title,
            summary,
            history,
            pulls,
            self.proposals.of(thread),
        )

    def status(self, thread: str, issue: bool, history: tuple[Note, ...], pulls: tuple[PullRequest, ...]) -> Status:
        running, pending, checking = (
            self.sessions.working_on(thread),
            self.inbox.pending(thread),
            self.inbox.checking(thread),
        )
        return status(running, pending, checking, self.sessions.paused(), history, pulls, issue)
