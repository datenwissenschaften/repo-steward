import asyncio
import fcntl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx
from claude_agent_sdk import McpServerConfig
from loguru import logger

from repo_steward import codex
from repo_steward.agent import PROJECT_SETTINGS, SKILLS, install_skills, options, work
from repo_steward.bugsink import ALLOWED_TOOLS, SERVER_NAME, Bugsink, bugsink_server
from repo_steward.config import Config
from repo_steward.discord import Channel
from repo_steward.environment import (
    BACKEND_KEY,
    BUGSINK_TOKEN,
    DISCORD_TOKEN,
    GITHUB_TOKEN,
    LOG_LEVEL,
    WORKSPACE,
    secret,
    setup_logging,
)
from repo_steward.followups import Outcome
from repo_steward.github import open_pull_request
from repo_steward.interface.brief import brief
from repo_steward.interface.clicks import DiscordClicks
from repo_steward.ops import SERVER_NAME as OPS_SERVER
from repo_steward.ops import Ops, host_ops, merged_table, ops_server, tool_names
from repo_steward.prompt import render
from repo_steward.proposals import Proposals
from repo_steward.repos import (
    ROOT,
    STOP_LEFTOVERS,
    Repo,
    agent_git,
    agent_run,
    changed,
    collect,
    discard,
    failing_check,
    prepare,
    push,
    read_as_agent,
    rules_checks,
    sync,
    title,
)
from repo_steward.reviews import APPROVED, Verdict, claude_review
from repo_steward.runs import publish_run

STAMP = "%Y-%m-%dT%H%M"
AGENT_DIR = "agent"
REPOS_DIR = "repos"
REPORTS_DIR = "reports"
MIRRORS_DIR = "mirrors"
LOGS_DIR = "logs"
LOCK_FILE = ".lock"
PROPOSALS_DIR = "proposals"
CLAUDE_FOOTER = "\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"
CODEX_FOOTER = "\n\n🤖 Generated with [Codex](https://developers.openai.com/codex)"
CODEX_SESSION = """

## This session

This session runs in Codex without the Bugsink and ops tools, so skip the steps that need them: the maintainer names
the Bugsink issue in the pull request, and it resolves once that is merged. When the cause is on a server rather than
in code, a full disk or a stopped service, change nothing and say so: the owner's reply in the thread hands it to a
session with the ops tools. Claude, not Codex, reviews your commit. The skills in {skills} are the team's methods;
read the one that fits, fix-a-bug for an error, before you start.

The newest event of the issue:

{trace}"""
NO_REPORT = "the session wrote no report"


@dataclass(slots=True, frozen=True)
class Proposed:
    pull_requests: list[str]
    dropped: list[str]

    def add(self, url: str | None, line: str) -> None:
        if url is None:
            self.dropped.append(line)
            return
        logger.success(line)
        self.pull_requests.append(url)


@dataclass(slots=True, frozen=True)
class Author:
    footer: str
    review: Callable[[Repo, str, str], Verdict]


def repo_of(config: Config, workspace: Path, checks: tuple[str, ...]) -> Repo:
    name = config.repository.short_name
    path = workspace / AGENT_DIR / REPOS_DIR / name
    return Repo(config.repository.name, path, workspace / MIRRORS_DIR / f"{name}.git", config.repository.rules, checks)


# the checks come from the rules on main, which only the owner merges
def synced(config: Config, token: str) -> Repo:
    repo = repo_of(config, WORKSPACE, ())
    sync(repo, token)
    return repo_of(config, WORKSPACE, rules_checks(repo))


# a pushed branch is never pushed again under a new name, so a pull request that did not open is reported, not retried
def proposed(repo: Repo, token: str, branch: str, commit: str, body: str) -> str | None:
    collect(repo, branch)
    push(repo, token, branch, commit)
    try:
        url: str = open_pull_request(token, repo.repository, branch, title(repo, branch), body)["html_url"]
    except httpx.HTTPError as error:
        logger.error(f"{repo.name}: {branch} is pushed but its pull request did not open: {error!r}")
        return None
    logger.success(f"{repo.name}: pull request {url}")
    return url


def dropped(repo: Repo, reason: str) -> str:
    logger.warning(f"{repo.name}: the change is dropped because {reason}")
    return f"No pull request for {repo.name}: {reason}, so its commit was dropped."


def reviewed(repo: Repo, token: str, branch: str, body: str, author: Author) -> tuple[str | None, str]:
    commit = agent_git(repo, "rev-parse", branch).strip()
    verdict = author.review(repo, commit, body)
    if not verdict.approved:
        return None, dropped(repo, f"{verdict.reviewer} rejected `{commit[:7]}`: {verdict.reason}")
    approval = f"{APPROVED.format(reviewer=verdict.reviewer, commit=commit)}: {verdict.reason}"
    url = proposed(repo, token, branch, commit, f"{body}\n\n{approval}{author.footer}")
    if url is None:
        return None, dropped(repo, f"the pull request for the pushed branch {branch} did not open; open it by hand")
    return url, f"{repo.name}: {approval}"


def propose(
    repo: Repo, token: str, branch: str, report: Path, fixes: str, environment: dict[str, str], author: Author
) -> Proposed:
    found = Proposed([], [])
    if changed(repo, branch):
        body = read_as_agent(report)
        if body is None:
            found.dropped.append(dropped(repo, NO_REPORT))
        elif (check := failing_check(repo, environment)) is not None:
            found.dropped.append(dropped(repo, f"`{check}` failed in the final checks"))
        else:
            found.add(*reviewed(repo, token, branch, body + fixes, author))
    discard(repo, branch)
    return found


def say_in(config: Config, thread: str | None) -> Callable[[str], object]:
    if thread is None:
        return logger.info
    post = Channel(secret(DISCORD_TOKEN), config.discord.channel).inside(thread).post
    return lambda text: post(brief(text))


def servers(config: Config, bugsink: Bugsink | None, ops: Ops | None, thread: str | None) -> dict[str, McpServerConfig]:
    found: dict[str, McpServerConfig] = {}
    if bugsink is not None:
        found[SERVER_NAME] = bugsink_server(bugsink)
    if ops is not None:
        backend = DiscordClicks(config.backend.url, secret(BACKEND_KEY))
        found[OPS_SERVER] = ops_server(ops, Proposals(WORKSPACE / PROPOSALS_DIR), backend, thread)
    return found


def claude_session(
    config: Config, token: str, request: str, cwd: Path, report: Path, bugsink: Bugsink | None, thread: str | None
) -> str | None:
    readable = (*config.sessions.readable, report.parent)
    ops = None
    if config.ops is not None:
        ops = host_ops(merged_table(token, config.repository.name, config.ops.table), say_in(config, thread))
    tools = [*(ALLOWED_TOOLS if bugsink is not None else []), *([] if ops is None else tool_names(ops.table))]
    agent_options = options(config, cwd, readable, servers(config, bugsink, ops, thread), tools)
    return asyncio.run(work(request, agent_options, config.sessions.minutes))


def codex_session(config: Config, request: str, cwd: Path, bugsink: Bugsink, issue: str) -> str | None:
    trace = asyncio.run(bugsink.stacktrace(issue))
    bugsink.fixed.append(issue)
    told = request + CODEX_SESSION.format(skills=cwd / PROJECT_SETTINGS / SKILLS.name, trace=trace)
    return codex.code(told, cwd, config.git.environment(), config.sessions.minutes)


def bugsink_of(config: Config) -> Bugsink | None:
    return None if config.bugsink is None else Bugsink(config.bugsink, secret(BUGSINK_TOKEN))


def session(config: Config, stamp: str, message: str | None, thread: str | None, issue: str | None) -> Outcome:
    codex.require_agent_sign_in()
    token = secret(GITHUB_TOKEN)
    bugsink = bugsink_of(config)
    branch = f"{config.repository.branch_prefix}{stamp}"
    repo = synced(config, token)
    prepare(repo, branch)
    report = WORKSPACE / AGENT_DIR / REPORTS_DIR / f"{stamp}.md"
    cwd = WORKSPACE / AGENT_DIR / REPOS_DIR
    product = None if config.repository.skills is None else repo.path / config.repository.skills
    install_skills(SKILLS, product, cwd)
    request = render(config, repo, token, message, report)
    if issue is None or bugsink is None:
        summary = claude_session(config, token, request, cwd, report, bugsink, thread)
        author = Author(CLAUDE_FOOTER, codex.review)
    else:
        summary = codex_session(config, request, cwd, bugsink, issue)
        author = Author(CODEX_FOOTER, partial(claude_review, config.sessions.model))
    agent_run(ROOT, *STOP_LEFTOVERS)
    fixed = [] if bugsink is None else bugsink.fixed
    fixes = "".join(f"\n\nBugsink: {issue}" for issue in fixed)
    found = propose(repo, token, branch, report, fixes, config.git.environment(), author)
    if config.backend.record_runs:
        publish_run(config.backend.url, secret(BACKEND_KEY), stamp, len(found.pull_requests), len(fixed))
    return Outcome(tuple(found.pull_requests), tuple(found.dropped), summary)


def maintain(config: Config, message: str | None, thread: str | None, issue: str | None) -> Outcome | None:
    for directory in (MIRRORS_DIR, LOGS_DIR):
        (WORKSPACE / directory).mkdir(parents=True, exist_ok=True)
    with (WORKSPACE / LOCK_FILE).open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            logger.info("Another maintainer run is active")
            return None
        stamp = datetime.now(UTC).strftime(STAMP)
        setup_logging(LOG_LEVEL, WORKSPACE / LOGS_DIR / f"{stamp}.log")
        return session(config, stamp, message, thread, issue)
