import re
import subprocess
from collections.abc import Callable
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from kanso_runner.plans import PLAN_PATH, Progress, chosen, open_steps, request
from loguru import logger

from repo_steward.config import QuietWindows, Repository
from repo_steward.followups import AGAIN, Outcome
from repo_steward.github import (
    CI_FAILED,
    MAIN,
    PULL_MERGED,
    ci_state,
    close_pull,
    delete_branch,
    failure_logs,
    file_at,
    mergeable,
    own_pulls,
    pull_state,
    workflow_runs,
)
from repo_steward.inbox import Inbox
from repo_steward.limits import UsageLimit
from repo_steward.merges import CONFLICTS, START_AGAIN, WORK_AGAIN, failures
from repo_steward.notes import reason_of
from repo_steward.sessions import RUN_FAILED, Sessions
from repo_steward.state import Stop, new_id, stamp

CHECK_EVERY = timedelta(minutes=5)
RETRY_AFTER = timedelta(hours=24)
FAILURES_ALLOWED = 2
READ_FAILURES = (subprocess.CalledProcessError, BlockingIOError, httpx.HTTPError)
HOLD_TIMEOUT_SECONDS = 10.0
PAUSE = "pause plans"
RESUME = "resume plans"
WORK_ON = re.compile(r"^work on (?P<name>[\w-]+)$")
PAUSED = "⏸️ Plans paused."
RESUMED = "▶️ Plans resumed."
FIRST = "📋 The {name} plan goes first."
FINISHED = "✅ The {name} plan is finished."
CLOSED = "{url} was closed without a merge"
STOPPED = """⏸️ {name} paused: a step failed twice. Retry?
{reason}

The step, from {path}:

{step}"""


# a pause lasts while the plan has an open step, and a day at most
def lifted(stop: Stop, texts: dict[str, str], now: datetime) -> bool:
    if stop.name not in texts or not open_steps(texts[stop.name]):
        return True
    return now >= datetime.fromisoformat(stop.since) + RETRY_AFTER


class PlanRecord:
    def __init__(self, inbox: Inbox) -> None:
        self.inbox = inbox
        self.work = inbox.state.plans

    def steer(self, said: str, exists: Callable[[str], bool]) -> str | None:
        if said in (PAUSE, RESUME):
            self.work.paused = said == PAUSE
            return PAUSED if self.work.paused else RESUMED
        found = WORK_ON.match(said)
        if found is None or not exists(PLAN_PATH.format(name=found["name"])):
            return None
        self.work.first = found["name"]
        self.lift([stop for stop in self.work.stopped if stop.name == self.work.first])
        return FIRST.format(name=self.work.first)

    def lift(self, stops: list[Stop]) -> None:
        for stop in stops:
            self.work.stopped.remove(stop)
            self.inbox.threads.remove(stop.thread)
            logger.info(f"Plan {stop.name} is no longer paused")

    def forget(self, texts: dict[str, str], now: datetime) -> None:
        if self.work.plan is not None and self.work.plan not in texts:
            self.inbox.notice(FINISHED.format(name=self.work.plan))
            self.work.plan, self.work.step, self.work.failures, self.work.note = None, None, 0, None
        if self.work.first not in texts:
            self.work.first = None
        self.lift([stop for stop in self.work.stopped if lifted(stop, texts, now)])
        self.save()

    def begin(self, name: str, step: str) -> str:
        if name != self.work.plan:
            self.work.failures, self.work.note = 0, None
        self.work.plan, self.work.step = name, step
        self.save()
        logger.info(f"Plan {name}: a session starts on {step.splitlines()[0]}")
        asked = request(name, step)
        return asked if self.work.note is None else asked + self.work.note

    def opened(self, url: str) -> None:
        self.work.pull = url
        self.save()

    def merged(self) -> None:
        self.work.pull, self.work.failures, self.work.note = None, 0, None
        self.save()

    def failed(self, reason: str, again: str) -> None:
        self.work.pull = None
        self.work.failures += 1
        self.work.note = again
        logger.warning(f"Plan {self.work.plan}: the step failed {self.work.failures} times: {reason}")
        if self.work.failures >= FAILURES_ALLOWED and self.work.plan is not None:
            name = self.work.plan
            text = STOPPED.format(name=name, path=PLAN_PATH.format(name=name), step=self.work.step, reason=reason)
            thread = new_id()
            self.inbox.threads.open(thread, text, False, None)
            self.work.stopped.append(Stop(name, thread, stamp()))
            self.work.failures = 0
        self.save()

    def save(self) -> None:
        self.inbox.save()


# the product's hold switch answers {"paused": true} while the owner holds every change back
def held_back(url: str, key: str) -> bool:
    answer = httpx.get(url, headers={"X-API-Key": key}, timeout=HOLD_TIMEOUT_SECONDS)
    return bool(answer.raise_for_status().json()["paused"])


def never_held() -> bool:
    return False


class Plans:
    def __init__(
        self,
        sessions: Sessions,
        repository: Repository,
        quiet: QuietWindows,
        token: str,
        read: Callable[[], dict[str, str]],
        start: Callable[[str], Outcome | None],
        held: Callable[[], bool],
    ) -> None:
        self.sessions = sessions
        self.record = PlanRecord(sessions.inbox)
        self.work = self.record.work
        self.repository = repository.name
        self.prefix = repository.branch_prefix
        self.quiet = quiet
        self.token = token
        self.read = read
        self.start = start
        self.held = held
        self.running: Future[Outcome | None] | None = None
        self.due = datetime.now(UTC)

    def busy(self) -> bool:
        return self.running is not None and not self.running.done()

    def command(self, text: str) -> str | None:
        return self.record.steer(text.strip().lower(), self.exists)

    def exists(self, path: str) -> bool:
        return file_at(self.token, self.repository, path, MAIN) is not None

    def poll(self) -> None:
        if self.running is not None and self.running.done():
            running, self.running = self.running, None
            self.finish(running)
        now = datetime.now(UTC)
        if not self.idle(now):
            return
        self.due = now + CHECK_EVERY
        if self.waiting():
            return
        try:
            if self.held():
                return
            texts = self.read()
        except READ_FAILURES as error:
            logger.warning(f"The plans were not read: {error!r}")
            return
        self.record.forget(texts, now)
        stopped = [stop.name for stop in self.work.stopped]
        if (found := chosen(texts, Progress(self.work.first, self.work.plan, stopped))) is not None:
            self.running = self.sessions.executor.submit(self.start, self.record.begin(*found))

    def idle(self, now: datetime) -> bool:
        return (
            now >= self.due
            and self.running is None
            and self.sessions.running is None
            and not self.work.paused
            and not self.sessions.inbox.state.pending
            and now >= self.sessions.paused_until
            and not self.quiet.blocks(now)
        )

    def waiting(self) -> bool:
        if (url := self.work.pull) is None:
            return False
        found = [pull for pull in own_pulls(self.token, self.repository, self.prefix) if pull["html_url"] == url]
        if not found and pull_state(self.token, self.repository, url.rsplit("/", 1)[1])[1] == PULL_MERGED:
            self.record.merged()
        elif not found:
            self.record.failed(CLOSED.format(url=url), AGAIN.format(reason=CLOSED.format(url=url)))
        # CI never runs on a conflict and nobody else resolves the steward's own pull request
        elif mergeable(self.token, self.repository, found[0]["number"]) is False:
            self.drop(found[0])
            self.record.failed(f"{url} {CONFLICTS}", START_AGAIN.format(url=url))
        elif ci_state(runs := workflow_runs(self.token, self.repository, found[0]["head"]["sha"])) != CI_FAILED:
            return True
        else:
            self.drop(found[0])
            logs = failure_logs(self.token, self.repository, runs)
            again = WORK_AGAIN.format(url=url, runs=failures(runs), logs=logs)
            self.record.failed(f"CI failed on {url}: {failures(runs)}", again)
        return False

    def drop(self, pull: dict[str, Any]) -> None:
        close_pull(self.token, self.repository, pull["number"])
        delete_branch(self.token, self.repository, pull["head"]["ref"])

    def finish(self, running: Future[Outcome | None]) -> None:
        if isinstance(error := running.exception(), UsageLimit):
            self.sessions.paused_until = error.until
            logger.warning(f"{error}; plan sessions pause")
            return
        if error is not None:
            logger.opt(exception=error).error(f"A plan session raised: {error!r}")
            reason = RUN_FAILED.format(error=error)
        elif (outcome := running.result()) is None:
            return
        elif outcome.pull_requests:
            self.record.opened(outcome.pull_requests[0])
            return
        else:
            reason = outcome.dropped[0] if outcome.dropped else reason_of(outcome.summary)
        self.record.failed(reason, AGAIN.format(reason=reason))
