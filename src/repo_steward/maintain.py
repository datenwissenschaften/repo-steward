import asyncio
import fcntl
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from claude_agent_sdk import McpServerConfig
from loguru import logger

from repo_steward import codex
from repo_steward.agent import SKILLS, install_skills, options, work
from repo_steward.backend import Backend
from repo_steward.bugsink import ALLOWED_TOOLS, SERVER_NAME, Bugsink, bugsink_server
from repo_steward.config import Config
from repo_steward.environment import (
    BACKEND_KEY,
    BUGSINK_TOKEN,
    GITHUB_TOKEN,
    LOG_LEVEL,
    WORKSPACE,
    secret,
    setup_logging,
)
from repo_steward.followups import Outcome
from repo_steward.github import open_pull_request
from repo_steward.interviews import ALLOWED_TOOLS as INTERVIEW_TOOLS
from repo_steward.interviews import SERVER_NAME as INTERVIEW_SERVER
from repo_steward.interviews import Interviews, interview_server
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
from repo_steward.reviews import APPROVED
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
ISSUE_SESSION = """

## This session

This session fixes the Bugsink issue {issue}, the alert of this request; read the fix-a-bug skill before you start.
The maintainer names the issue in the pull request, and it resolves once that is merged.

The stack trace of its newest event:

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


# where a session reports: the thread its ops steps, proposals and interviews belong to, and how a line reaches it
@dataclass(slots=True, frozen=True)
class Where:
    thread: str | None
    say: Callable[[str], object]
    interviews: Interviews | None

    @property
    def interviewing(self) -> bool:
        return self.thread is not None and self.interviews is not None


NOWHERE = Where(None, logger.info, None)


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


def reviewed(repo: Repo, token: str, branch: str, body: str) -> tuple[str | None, str]:
    commit = agent_git(repo, "rev-parse", branch).strip()
    verdict = codex.review(repo, commit, body)
    if not verdict.approved:
        return None, dropped(repo, f"{verdict.reviewer} rejected `{commit[:7]}`: {verdict.reason}")
    approval = f"{APPROVED.format(reviewer=verdict.reviewer, commit=commit)}: {verdict.reason}"
    url = proposed(repo, token, branch, commit, f"{body}\n\n{approval}{CLAUDE_FOOTER}")
    if url is None:
        return None, dropped(repo, f"the pull request for the pushed branch {branch} did not open; open it by hand")
    return url, f"{repo.name}: {approval}"


def propose(repo: Repo, token: str, branch: str, report: Path, fixes: str, environment: dict[str, str]) -> Proposed:
    found = Proposed([], [])
    if changed(repo, branch):
        body = read_as_agent(report)
        if body is None:
            found.dropped.append(dropped(repo, NO_REPORT))
        elif (check := failing_check(repo, environment)) is not None:
            found.dropped.append(dropped(repo, f"`{check}` failed in the final checks"))
        else:
            found.add(*reviewed(repo, token, branch, body + fixes))
    discard(repo, branch)
    return found


def servers(config: Config, bugsink: Bugsink | None, ops: Ops | None, where: Where) -> dict[str, McpServerConfig]:
    found: dict[str, McpServerConfig] = {}
    if where.thread is not None and where.interviews is not None:
        found[INTERVIEW_SERVER] = interview_server(where.interviews, where.thread)
    if bugsink is not None:
        found[SERVER_NAME] = bugsink_server(bugsink)
    if ops is not None:
        backend = Backend(config.backend.url, secret(BACKEND_KEY))
        found[OPS_SERVER] = ops_server(ops, Proposals(WORKSPACE / PROPOSALS_DIR), backend, where.thread)
    return found


def claude_session(
    config: Config, token: str, request: str, paths: tuple[Path, Path], bugsink: Bugsink | None, where: Where
) -> str | None:
    cwd, report = paths
    readable = (*config.sessions.readable, report.parent)
    ops = None
    if config.ops is not None:
        ops = host_ops(merged_table(token, config.repository.name, config.ops.table), where.say)
    tools = [*(ALLOWED_TOOLS if bugsink is not None else []), *([] if ops is None else tool_names(ops.table))]
    tools += INTERVIEW_TOOLS if where.interviewing else []
    agent_options = options(config, cwd, readable, servers(config, bugsink, ops, where), tools)
    return asyncio.run(work(request, agent_options, config.sessions.minutes))


# the alert's own issue is named in the pull request whether or not the session names it with resolve_fixed
def took_on(bugsink: Bugsink, issue: str) -> str:
    bugsink.fixed.append(issue)
    return ISSUE_SESSION.format(issue=issue, trace=asyncio.run(bugsink.stacktrace(issue)))


def bugsink_of(config: Config) -> Bugsink | None:
    return None if config.bugsink is None else Bugsink(config.bugsink, secret(BUGSINK_TOKEN))


def session(config: Config, stamp: str, message: str | None, where: Where, issue: str | None) -> Outcome:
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
    request = render(config, repo, token, message, report, where.interviewing)
    if issue is not None and bugsink is not None:
        request += took_on(bugsink, issue)
    summary = claude_session(config, token, request, (cwd, report), bugsink, where)
    agent_run(ROOT, *STOP_LEFTOVERS)
    fixed = [] if bugsink is None else list(dict.fromkeys(bugsink.fixed))
    fixes = "".join(f"\n\nBugsink: {issue}" for issue in fixed)
    found = propose(repo, token, branch, report, fixes, config.git.environment())
    if config.backend.record_runs:
        publish_run(config.backend.url, secret(BACKEND_KEY), stamp, len(found.pull_requests), len(fixed))
    return Outcome(tuple(found.pull_requests), tuple(found.dropped), summary)


def maintain(config: Config, message: str | None, where: Where, issue: str | None) -> Outcome | None:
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
        return session(config, stamp, message, where, issue)
