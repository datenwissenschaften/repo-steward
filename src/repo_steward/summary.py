import asyncio
from datetime import UTC, datetime

from claude_agent_sdk import ClaudeAgentOptions, ProcessError
from loguru import logger

from repo_steward.agent import work
from repo_steward.issues import Issue, plain_summary
from repo_steward.limits import UsageLimit
from repo_steward.prompt import DISCORD
from repo_steward.sessions import Sessions

SUMMARY_MINUTES = 2
PROMPT = """Summarise this Bugsink issue for the owner. The first line says what broke and where, the line
of why says how often and since when, and the likely cause follows only if the event shows it. Answer with the
summary only.

{discord}

Issue {short_id} in {project}, level {level}: {title}
{events} events, first seen {first_seen}, last seen {last_seen}.

The newest event:
{trace}"""


class Summaries:
    def __init__(self, options: ClaudeAgentOptions, sessions: Sessions) -> None:
        self.options = options
        self.sessions = sessions

    def __call__(self, issue: Issue) -> str:
        if datetime.now(UTC) < self.sessions.paused_until:
            return plain_summary(issue)
        prompt = PROMPT.format(
            discord=DISCORD.read_text(encoding="utf-8"),
            short_id=issue.short_id,
            project=issue.project,
            level=issue.level,
            title=issue.title,
            events=issue.events,
            first_seen=issue.first_seen,
            last_seen=issue.last_seen,
            trace=issue.trace,
        )
        try:
            summary = asyncio.run(work(prompt, self.options, SUMMARY_MINUTES))
        except UsageLimit as limit:
            self.sessions.paused_until = limit.until
            logger.warning(f"{limit}; Bugsink issues get plain summaries")
            return plain_summary(issue)
        # a session's end stops every agent process, a summary running beside it included
        except ProcessError as error:
            logger.warning(f"The summary of {issue.short_id} was stopped: {error}")
            return plain_summary(issue)
        return plain_summary(issue) if summary is None else summary
