import time
from collections.abc import Callable
from functools import partial
from queue import Empty, SimpleQueue

import httpx
from loguru import logger

POLLED = "Every poll step was answered"

Work = Callable[[], None]


class Loop:
    """Runs every change to the steward's state on one thread, whichever thread asked for it."""

    def __init__(self) -> None:
        self.calls: SimpleQueue[Work] = SimpleQueue()

    def call(self, work: Work) -> None:
        self.calls.put(work)

    def react(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while True:
            try:
                work = self.calls.get(timeout=max(deadline - time.monotonic(), 0))
            except Empty:
                return
            work()


def answered(step: Work) -> bool:
    try:
        step()
    except httpx.HTTPError as error:
        logger.warning(f"A poll was not answered: {error!r}")
        return False
    return True


def polled_once(steps: tuple[Work, ...], loop: Loop) -> bool:
    answers: list[bool] = []
    for step in steps:
        answers.append(answered(step))
        answered(partial(loop.react, 0))
    return all(answers)


def listen(steps: tuple[Work, ...], loop: Loop, seconds: int) -> None:
    polled = False
    while True:
        if polled_once(steps, loop) and not polled:
            logger.success(POLLED)
            polled = True
        answered(partial(loop.react, seconds))
