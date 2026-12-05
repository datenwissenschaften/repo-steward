from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from repo_steward.console import screens
from repo_steward.console.brief import brief
from repo_steward.console.cards import item_card, last_at, section, title_of
from repo_steward.console.display import DONE, MAINTAINER, NEEDS, REPLIES, WORKING, Display, Entry, Listed, View
from repo_steward.console.items import Item, PullRequest, Status
from repo_steward.console.lifecycle import status
from repo_steward.console.notes import thread_view
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.console.times import Moment
from repo_steward.github import PULL_URL, pull_state
from repo_steward.inbox import Inbox
from repo_steward.interviews import ASKS, Interviews
from repo_steward.issues import IssueBoard
from repo_steward.proposals import Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import Note

RANKS = {NEEDS: 0, WORKING: 1, DONE: 2, REPLIES: 3}


def pulls_in(token: str, history: tuple[Note, ...]) -> tuple[PullRequest, ...]:
    found = dict.fromkeys(match for note in history for match in PULL_URL.findall(note.text))
    return tuple(
        PullRequest(f"https://github.com/{repository}/pull/{number}", *pull_state(token, repository, number))
        for repository, number in found
    )


# what needs the owner first, then what runs, then what is done; the newest first within each
def ordered(items: list[Item]) -> list[Item]:
    newest = sorted(items, key=last_at, reverse=True)
    return sorted(newest, key=lambda item: RANKS[section(item)])


def listed(item: Item, moment: Moment) -> Listed:
    asking = None if item.interview is None else ASKS.format(question=item.interview.questions[0].question)
    headline = brief(item.status.line if asking is None else asking).headline
    return Listed(item.thread, title_of(item)[0], headline, section(item), moment.ago(last_at(item)))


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
        zone: ZoneInfo,
        interviews: Interviews,
    ) -> None:
        self.inbox = inbox
        self.sessions = sessions
        self.issues = issues
        self.proposals = proposals
        self.display = display
        self.token, self.backend = where
        self.shortcuts = shortcuts
        self.zone = zone
        self.interviews = interviews

    def poll(self) -> None:
        threads = self.inbox.threads.known
        self.proposals.keep(set(threads))
        items = ordered([self.item(thread) for thread in threads])
        moment = Moment(datetime.now(UTC), self.zone)
        views = {item.thread: thread_view(item, self.backend, moment) for item in items}
        self.display.show(self.board(items, moment), views, tuple(listed(item, moment) for item in items))

    def board(self, items: list[Item], moment: Moment) -> View:
        state = self.inbox.state
        messages = [
            (item_card(item, self.backend, moment), Entry(f"item-{item.thread}", section(item), MAINTAINER))
            for item in items
        ]
        messages += screens.plans(state.plans, self.sessions.paused(), moment)
        if self.issues is not None and self.issues.backlog is not None:
            messages.append(screens.backlog(self.issues.backlog))
        messages += screens.replies(state.notices, moment)
        messages += [(report, Entry(report.id, REPLIES, MAINTAINER)) for report in self.shortcuts.reports.values()]
        compose = screens.compose(*self.shortcuts.compose_parts(), state.plans.paused)
        return View((compose, *(surface for surface, _ in messages)), tuple(entry for _, entry in messages))

    def item(self, thread: str) -> Item:
        kept = self.inbox.threads.known[thread]
        history = tuple(kept.notes)
        pulls = pulls_in(self.token, history)
        title, _, summary = kept.text.partition("\n")
        return Item(
            thread,
            kept.alert,
            kept.opened,
            self.status(thread, kept.alert, history, pulls),
            title,
            summary,
            history,
            pulls,
            self.proposals.of(thread),
            self.interviews.open_in(thread),
        )

    def status(self, thread: str, issue: bool, history: tuple[Note, ...], pulls: tuple[PullRequest, ...]) -> Status:
        running, pending, checking = (
            self.sessions.working_on(thread),
            self.inbox.pending(thread),
            self.inbox.checking(thread),
        )
        return status(running, pending, checking, self.sessions.paused(), history, pulls, issue)
