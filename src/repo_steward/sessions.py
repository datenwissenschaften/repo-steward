from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime

from loguru import logger

from repo_steward.followups import Followups, Outcome
from repo_steward.inbox import Inbox
from repo_steward.interface.lifecycle import PAUSED_NOTE, WORKING_NOTE
from repo_steward.limits import UsageLimit
from repo_steward.state import Request, save_state

RUN_FAILED = "the run failed: {error!r}"


class Sessions:
    def __init__(
        self,
        inbox: Inbox,
        handle: Callable[[Request], Outcome | None],
        busy: Callable[[], bool],
        resolve: Callable[[str], None],
    ) -> None:
        self.inbox = inbox
        self.handle = handle
        self.busy = busy
        self.followups = Followups(inbox.threads, inbox.resume, resolve)
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.running: Future[Outcome | None] | None = None
        self.current: Request | None = None
        self.paused_until = datetime.now(UTC)

    def working_on(self, thread: str) -> bool:
        return self.running is not None and self.current is not None and self.current.thread == thread

    def paused(self) -> datetime | None:
        return self.paused_until if datetime.now(UTC) < self.paused_until else None

    def prefer(self, thread: str) -> None:
        pending = self.inbox.state.pending
        start = int(self.running is not None)
        pending[start:] = sorted(pending[start:], key=lambda request: request.thread != thread)
        save_state(self.inbox.path, self.inbox.state)

    def step(self) -> None:
        if self.running is not None:
            if not self.running.done():
                return
            running, self.running = self.running, None
            self.finish(running)
        pending = self.inbox.state.pending
        if pending and datetime.now(UTC) >= self.paused_until and not self.busy():
            if self.current != pending[0]:
                self.inbox.threads.note(pending[0].thread, WORKING_NOTE)
            self.current = pending[0]
            self.running = self.executor.submit(self.handle, self.current)

    def finish(self, running: Future[Outcome | None]) -> None:
        pending = self.inbox.state.pending
        if pending[:1] != [self.current]:
            logger.info(f"Discord request {self.current} was deleted, so its result is dropped")
            return
        if isinstance(error := running.exception(), UsageLimit):
            self.paused_until = error.until
            self.current = None
            self.inbox.threads.note(pending[0].thread, PAUSED_NOTE.format(until=error.until))
            logger.warning(f"{error}; sessions pause")
            return
        if error is not None:
            logger.opt(exception=error).error(f"A Discord request raised: {error!r}")
            self.followups.retry(self.close().thread, RUN_FAILED.format(error=error))
            return
        outcome = running.result()
        if outcome is None:
            self.inbox.queued(pending[0])
            return
        self.followups.settle(self.close(), outcome)

    def close(self) -> Request:
        request = self.inbox.state.pending.pop(0)
        self.current = None
        save_state(self.inbox.path, self.inbox.state)
        logger.info(f"Discord request {request.message} is done")
        return request
