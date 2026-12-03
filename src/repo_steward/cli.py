import fcntl
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Annotated

import typer
from kanso_runner.plans import read_plans
from loguru import logger

from repo_steward.agent import answer_options
from repo_steward.approvals import approve, deny
from repo_steward.config import Config, load_config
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
from repo_steward.inbox import Inbox, listen
from repo_steward.interface.buttons import Buttons
from repo_steward.interface.clicks import DiscordClicks
from repo_steward.interface.workbench import Workbench
from repo_steward.issues import IssueBoard, code_issue
from repo_steward.limits import UsageLimit
from repo_steward.maintain import AGENT_DIR, LOCK_FILE, LOGS_DIR, PROPOSALS_DIR, REPOS_DIR, bugsink_of, maintain, synced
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
        maintain(load_config(config), None, None, None)
    except UsageLimit as limit:
        logger.warning(f"{limit}; the scheduled run is skipped")


@app.command()
def ask(config: ConfigFile, message: Annotated[str, typer.Option()]) -> None:
    """Run one session on a request."""
    maintain(load_config(config), message, None, None)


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


def server_steps(
    config: Config, token: str, inbox: Inbox, proposals: Proposals, clicks: DiscordClicks
) -> tuple[Callable[[str], None], tuple[Callable[[], None], ...]]:
    if config.ops is None:
        return no_ops, ()
    table = merged_table(token, config.repository.name, config.ops.table)
    enablings = Enablings(WORKSPACE, host_ops(table, logger.debug), inbox.threads.note)
    drift = Drift(
        token, (config.repository.name, config.ops.table), host_ops(table, logger.debug), proposals, enablings, inbox
    )

    def ops_in(thread: str) -> Ops:
        return host_ops(table, lambda text: inbox.threads.note(thread, text))

    return partial(approve, proposals, enablings, clicks, ops_in), (enablings.poll, drift.poll)


@app.command()
def inbox(config: ConfigFile) -> None:
    """Listen to the owner's Discord channel, the alerts, the plans and the open pull requests."""
    settings = load_config(config)
    (WORKSPACE / LOGS_DIR).mkdir(parents=True, exist_ok=True)
    setup_logging(LOG_LEVEL, WORKSPACE / LOGS_DIR / INBOX_LOG)
    token = secret(GITHUB_TOKEN)
    channel = Channel(secret(DISCORD_TOKEN), settings.discord.channel)
    plans: Plans
    issues: IssueBoard | None
    owner_inbox = Inbox(channel, settings.discord.owner, WORKSPACE, lambda text: plans.command(text))
    server = () if settings.bugsink is None else settings.bugsink.server_projects

    def handle(request: Request) -> Outcome | None:
        issue = None if issues is None else code_issue(issues.shown, server, request)
        return maintain(settings, request.text, request.thread, issue)

    def resolve(thread: str) -> None:
        if issues is not None:
            issues.resolve(thread)

    sessions = Sessions(owner_inbox, handle, lambda: plans.busy(), resolve)
    issues = board(settings, owner_inbox, sessions)
    clicks = DiscordClicks(settings.backend.url, secret(BACKEND_KEY))
    proposals = Proposals(WORKSPACE / PROPOSALS_DIR)
    start = partial(maintain, settings, thread=None, issue=None)
    read = partial(plan_texts, settings, token)
    plans = Plans(sessions, settings.repository, settings.quiet, token, read, start, held(settings))
    workbench = Workbench(owner_inbox, sessions, issues, token, proposals)
    approved, ops_steps = server_steps(settings, token, owner_inbox, proposals, clicks)
    buttons = Buttons(workbench, clicks, approved, partial(deny, proposals, owner_inbox.threads))
    buttons.start()
    table = None if settings.ops is None else settings.ops.table
    merges = Merges(owner_inbox, workbench.histories, settings.repository, table, settings.quiet, token, proposals)
    alerts = () if issues is None else (issues.poll,)
    steps = (*alerts, owner_inbox.poll, sessions.step, plans.poll, workbench.poll, merges.poll, *ops_steps)
    listen(steps, buttons.react, settings.sessions.poll_seconds)
