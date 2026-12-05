import fcntl
from collections.abc import Callable
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Annotated

import httpx
import typer
from kanso_runner.plans import read_plans
from loguru import logger

from repo_steward.agent import answer_options
from repo_steward.approvals import approve, deny
from repo_steward.backend import Backend
from repo_steward.config import Config, load_config
from repo_steward.console.actions import Actions
from repo_steward.console.display import Display
from repo_steward.console.push import Pusher
from repo_steward.console.serve import serve
from repo_steward.console.shortcuts import Shortcuts
from repo_steward.console.workbench import Workbench
from repo_steward.drift import Drift
from repo_steward.enablings import Enablings
from repo_steward.environment import BACKEND_KEY, GITHUB_TOKEN, LOG_LEVEL, VAPID_KEY, WORKSPACE, secret, setup_logging
from repo_steward.followups import Outcome
from repo_steward.github import MAIN
from repo_steward.inbox import Inbox
from repo_steward.interviews import Interviews
from repo_steward.issues import IssueBoard, code_issue
from repo_steward.limits import UsageLimit
from repo_steward.loop import Loop, listen
from repo_steward.maintain import (
    AGENT_DIR,
    LOCK_FILE,
    LOGS_DIR,
    NOWHERE,
    PROPOSALS_DIR,
    REPOS_DIR,
    Where,
    bugsink_of,
    maintain,
    synced,
)
from repo_steward.merges import Merges
from repo_steward.ops import Ops, host_ops, merged_table
from repo_steward.plans import Plans, held_back, never_held
from repo_steward.proposals import Proposals
from repo_steward.sessions import Sessions
from repo_steward.state import Request
from repo_steward.summary import Summaries

INBOX_LOG = "inbox.log"

app = typer.Typer(help="An AI maintainer that runs your repository.")
ConfigFile = Annotated[Path, typer.Option("--config", envvar="REPO_STEWARD_CONFIG", help="the steward's YAML config")]


@app.command()
def run(config: ConfigFile) -> None:
    """Run one scheduled session on the most important work of the repository."""
    try:
        maintain(load_config(config), None, NOWHERE, None)
    except UsageLimit as limit:
        logger.warning(f"{limit}; the scheduled run is skipped")


@app.command()
def ask(config: ConfigFile, message: Annotated[str, typer.Option()]) -> None:
    """Run one session on a request."""
    maintain(load_config(config), message, NOWHERE, None)


# the inbox reads the mirror only while no session holds it
def plan_texts(config: Config, token: str) -> dict[str, str]:
    with (WORKSPACE / LOCK_FILE).open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return read_plans(synced(config, token).mirror, MAIN)


def held(config: Config) -> Callable[[], bool]:
    if config.plans.hold_url is None:
        return never_held
    return partial(held_back, config.plans.hold_url, secret(BACKEND_KEY))


def summaries(config: Config, sessions: Sessions) -> Summaries:
    return Summaries(answer_options(config.sessions.summary_model, WORKSPACE / AGENT_DIR / REPOS_DIR), sessions)


def board(config: Config, inbox: Inbox, sessions: Sessions) -> IssueBoard | None:
    bugsink = bugsink_of(config)
    if bugsink is None or config.bugsink is None:
        return None
    return IssueBoard(bugsink, inbox, summaries(config, sessions), WORKSPACE, config.bugsink.server_projects)


def no_ops(proposal: str) -> None:
    raise RuntimeError(f"proposal {proposal} needs the ops tools, and the config has no ops section")


# a line from another thread, such as a session's ops step, reaches its thread through the loop
def told(loop: Loop, inbox: Inbox, thread: str) -> Callable[[str], None]:
    return lambda text: loop.call(partial(inbox.threads.note, thread, text))


def server_steps(
    config: Config, token: str, inbox: Inbox, proposals: Proposals, loop: Loop
) -> tuple[Callable[[str], None], tuple[Callable[[], None], ...]]:
    if config.ops is None:
        return no_ops, ()
    table = merged_table(token, config.repository.name, config.ops.table)
    enablings = Enablings(WORKSPACE, host_ops(table, logger.debug), inbox.threads.note)
    drift = Drift(
        token, (config.repository.name, config.ops.table), host_ops(table, logger.debug), proposals, enablings, inbox
    )

    def ops_in(thread: str) -> Ops:
        return host_ops(table, told(loop, inbox, thread))

    backend = Backend(config.backend.url, secret(BACKEND_KEY))
    return partial(approve, proposals, enablings, backend, ops_in), (enablings.poll, drift.poll)


@app.command()
def inbox(config: ConfigFile) -> None:
    """Run the steward: the owner's console, the alerts, the plans and the open pull requests."""
    settings = load_config(config)
    (WORKSPACE / LOGS_DIR).mkdir(parents=True, exist_ok=True)
    setup_logging(LOG_LEVEL, WORKSPACE / LOGS_DIR / INBOX_LOG)
    token = secret(GITHUB_TOKEN)
    loop, display = Loop(), Display()
    pusher = Pusher(WORKSPACE, secret(VAPID_KEY), settings.console.url)
    plans: Plans
    issues: IssueBoard | None
    owner_inbox = Inbox(WORKSPACE, lambda text: plans.command(text), pusher)
    interviews = Interviews(loop.call, owner_inbox.threads, timedelta(minutes=settings.sessions.interview_minutes))
    server = () if settings.bugsink is None else settings.bugsink.server_projects

    def handle(request: Request) -> Outcome | None:
        issue = None if issues is None else code_issue(issues.shown, server, request)
        where = Where(request.thread, told(loop, owner_inbox, request.thread), interviews)
        return maintain(settings, request.text, where, issue)

    def resolve(thread: str) -> None:
        if issues is not None:
            issues.resolve(thread)

    sessions = Sessions(owner_inbox, handle, lambda: plans.busy(), resolve)
    issues = board(settings, owner_inbox, sessions)
    proposals = Proposals(WORKSPACE / PROPOSALS_DIR)
    start = partial(maintain, settings, where=NOWHERE, issue=None)
    read = partial(plan_texts, settings, token)
    plans = Plans(sessions, settings.repository, settings.quiet, token, read, start, held(settings))
    shortcuts = Shortcuts(settings.console.shortcuts, httpx.HTTPTransport())
    where = (token, settings.backend.url)
    zone = settings.console.time_zone
    workbench = Workbench(owner_inbox, sessions, issues, proposals, display, where, shortcuts, zone, interviews)
    approved, ops_steps = server_steps(settings, token, owner_inbox, proposals, loop)
    actions = Actions(workbench, proposals, (approved, partial(deny, proposals, owner_inbox.threads)))
    table = None if settings.ops is None else settings.ops.table
    merges = Merges(owner_inbox, settings.repository, table, settings.quiet, token, proposals)
    alerts = () if issues is None else (issues.poll,)
    serve(settings.console, display, loop, actions, pusher)
    steps = (*alerts, sessions.step, plans.poll, merges.poll, *ops_steps, workbench.poll)
    listen(steps, loop, settings.sessions.poll_seconds)
