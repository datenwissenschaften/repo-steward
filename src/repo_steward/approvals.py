import threading
from collections.abc import Callable

import httpx
from loguru import logger

from repo_steward.enablings import Enablings
from repo_steward.interface.clicks import DiscordClicks
from repo_steward.interface.lifecycle import DENIED_NOTE
from repo_steward.ops import Ops
from repo_steward.proposals import ENABLE, Proposal, Proposals
from repo_steward.threads import Threads

APPROVING = "approving-"
APPROVAL_FAILURES = (httpx.HTTPError, OSError, ValueError)

OpsIn = Callable[[str], Ops]


def approve(proposals: Proposals, enablings: Enablings, backend: DiscordClicks, ops_in: OpsIn, proposal: str) -> None:
    found = proposals.read(proposal)
    running = f"{APPROVING}{proposal}"
    if found is None or any(thread.name == running for thread in threading.enumerate()):
        logger.info(f"Proposal {proposal} runs, ran or went already")
    elif found.words[0] == ENABLE:
        enablings.watch(found)
        proposals.take(proposal)
    else:
        arguments = (proposals, backend, ops_in, found)
        threading.Thread(target=run_approved, args=arguments, name=running, daemon=True).start()


# the ssh call may take minutes, so it runs beside the button loop; a step that ran is deleted, whatever its exit code
def run_approved(proposals: Proposals, backend: DiscordClicks, ops_in: OpsIn, proposal: Proposal) -> None:
    try:
        ops_in(proposal.thread).send(proposal.host, proposal.words, (backend.approval(proposal.id),))
    except APPROVAL_FAILURES as error:
        logger.opt(exception=error).error(f"Approved proposal {proposal.id} did not run, so it stays: {error!r}")
        return
    proposals.take(proposal.id)


def deny(proposals: Proposals, threads: Threads, proposal: str) -> None:
    taken = proposals.take(proposal)
    if taken is None:
        logger.info(f"Proposal {proposal} ran or went already")
        return
    threads.note(taken.thread, DENIED_NOTE.format(step=" ".join(taken.words), host=taken.host))
