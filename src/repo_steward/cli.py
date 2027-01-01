import fcntl
import re
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import httpx
import typer
from kanso_runner.plans import read_plans
from loguru import logger

from repo_steward.agent import answer_options
from repo_steward.backend import Backend
from repo_steward.config import Config, load_config
from repo_steward.digest import LONGEST_SUBJECT, Digest, brief, clipped
from repo_steward.discord import Channel
from repo_steward.drift import Drift
from repo_steward.enablings import Enablings
from repo_steward.environment import (
    BACKEND_KEY,
    DISCORD_TOKEN,
    GITHUB_TOKEN,
    LOG_LEVEL,
    WORKSPACE,
    secret,
    setup_logging,
)
from repo_steward.followups import Outcome
from repo_steward.github import MAIN
from repo_steward.inbox import Inbox
from repo_steward.issues import IssueBoard, code_issue
from repo_steward.limits import UsageLimit
from repo_steward.loop import Loop, listen
from repo_steward.maintain import AGENT_DIR, LOCK_FILE, LOGS_DIR, REPOS_DIR, bugsink_of, maintain, synced
from repo_steward.merges import Merges
from repo_steward.ops import host_ops, merged_table
from repo_steward.owner import OwnerMessages
from repo_steward.plans import Plans, held_back, never_held
from repo_steward.reviews import Reviews
from repo_steward.sessions import Sessions
from repo_steward.state import Request
from repo_steward.summary import Summaries
from repo_steward.threads import title

INBOX_LOG = "inbox.log"
STEP_TITLE = re.compile(r"^(?P<number>\d+\.) \*\*(?P<title>[^*]+?):?\*\*")


def unkept(message: str) -> None:
    logger.info(f"The mention {message} has no thread, so it stays until the owner deletes it")


# a session without a thread tells its steps only in the log
LOGGED = (logger.info, unkept)

app = typer.Typer(help="An AI maintainer that runs your repository.")
ConfigFile = Annotated[Path, typer.Option("--config", envvar="REPO_STEWARD_CONFIG", help="the steward's YAML config")]


@app.command()
def run(config: ConfigFile) -> None:
    """Run one scheduled session on the most important work of the repository."""
    try:
        maintain(load_config(config), None, LOGGED, None)
    except UsageLimit as limit:
        logger.warning(f"{limit}; the scheduled run is skipped")


@app.command()
def ask(config: ConfigFile, message: Annotated[str, typer.Option()]) -> None:
    """Run one session on a request."""
    maintain(load_config(config), message, LOGGED, None)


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


def board(config: Config, inbox: Inbox, written: Summaries) -> IssueBoard | None:
    bugsink = bugsink_of(config)
    if bugsink is None or config.bugsink is None:
        return None
    return IssueBoard(bugsink, inbox, written, WORKSPACE, config.bugsink.server_projects)


# a line from another thread, such as a session's ops step or its mention, reaches its thread through the loop
def told(loop: Loop, inbox: Inbox, thread: str) -> tuple[Callable[[str], None], Callable[[str], None]]:
    return (
        lambda text: loop.call(partial(inbox.threads.note, thread, text)),
        lambda message: loop.call(partial(inbox.threads.mentioned, thread, message)),
    )


def no_table() -> None:
    logger.debug("The config has no ops section, so a merge changes no ops table")


# after a merge the drift check asks the backend to sign main's ops table when a gate does not run it yet
def server_steps(
    config: Config, token: str, digest: Digest
) -> tuple[Callable[[], None], tuple[Callable[[], None], ...]]:
    if config.ops is None:
        return no_table, ()
    table = merged_table(token, config.repository.name, config.ops.table)
    backend = Backend(config.backend.url, secret(BACKEND_KEY))
    enablings = Enablings(WORKSPACE, host_ops(table, logger.debug), backend, partial(digest.add, None))
    drift = Drift(token, (config.repository.name, config.ops.table), host_ops(table, logger.debug), enablings)
    return drift.soon, (enablings.poll, drift.poll)


# a plan step is one long line; its bold lead, such as "2. **Title:** ...", names it without cutting a sentence
def step_title(step: str) -> str:
    line = step.splitlines()[0]
    found = STEP_TITLE.match(line)
    return line if found is None else f"{found['number']} {found['title']}"


def still_open(inbox: Inbox, sessions: Sessions, issues: IssueBoard | None, zone: ZoneInfo) -> list[str]:
    known, work = inbox.threads.known, inbox.state.plans
    waiting = dict.fromkeys(request.thread for request in inbox.state.pending)
    lines = [f"⏳ {brief(title(known[thread].text))}" for thread in waiting]
    alerts = [brief(title(kept.text)) for thread, kept in known.items() if kept.alert and thread not in waiting]
    lines += [f"🚨 Bugsink: {', '.join(alerts)}"] if alerts else []
    if work.plan is not None and work.step is not None:
        lines.append(f"📋 {work.plan}: {clipped(step_title(work.step), LONGEST_SUBJECT)}")
    stopped = [stop.name for stop in work.stopped]
    lines += [f"⏸️ Paused after a step failed twice: {', '.join(stopped)}"] if stopped else []
    lines += ["⏸️ Plans are paused"] if work.paused else []
    if sessions.paused_until > datetime.now(UTC):
        lines.append(f"⏸️ Sessions wait for the usage limit until {sessions.paused_until.astimezone(zone):%H:%M}")
    if issues is not None and issues.backlog:
        lines.append(f"{issues.backlog} older Bugsink issues wait until they recur")
    return lines


@app.command()
def inbox(config: ConfigFile) -> None:
    """Run the steward: the owner's Discord channel and digest, the alerts, the plans and the open pull requests."""
    settings = load_config(config)
    (WORKSPACE / LOGS_DIR).mkdir(parents=True, exist_ok=True)
    setup_logging(LOG_LEVEL, WORKSPACE / LOGS_DIR / INBOX_LOG)
    token = secret(GITHUB_TOKEN)
    loop = Loop()
    channel = Channel(secret(DISCORD_TOKEN), settings.discord, httpx.HTTPTransport())
    digest = Digest(WORKSPACE, channel, settings.discord)
    plans: Plans
    issues: IssueBoard | None
    owner_inbox = Inbox(WORKSPACE, lambda text: plans.command(text), channel, digest)
    server = () if settings.bugsink is None else settings.bugsink.server_projects

    def handle(request: Request) -> Outcome | None:
        issue = None if issues is None else code_issue(issues.shown, server, request)
        return maintain(settings, request.text, told(loop, owner_inbox, request.thread), issue)

    sessions = Sessions(owner_inbox, handle, lambda: plans.busy())
    written = summaries(settings, sessions)
    issues = board(settings, owner_inbox, written)
    start = partial(maintain, settings, told=LOGGED, issue=None)
    read = partial(plan_texts, settings, token)
    plans = Plans(sessions, settings.repository, settings.quiet, token, read, start, held(settings))
    merged, ops_steps = server_steps(settings, token, digest)
    reviews = None if settings.review is None else Reviews(owner_inbox, settings.review, token, WORKSPACE)
    merges = Merges(owner_inbox, settings.repository, settings.quiet, token, merged, reviews)
    owner = OwnerMessages(WORKSPACE, owner_inbox)

    def daily() -> None:
        if digest.poll(partial(still_open, owner_inbox, sessions, issues, settings.discord.time_zone), written.worded):
            owner_inbox.settle()

    alerts = () if issues is None else (issues.poll,)
    steps = (owner.poll, *alerts, sessions.step, plans.poll, merges.poll, *ops_steps, daily)
    listen(steps, loop, settings.sessions.poll_seconds)
