import asyncio
import json
import re
from datetime import UTC, datetime

from claude_agent_sdk import ClaudeAgentOptions, ProcessError
from loguru import logger
from pydantic import TypeAdapter, ValidationError

from repo_steward.agent import work
from repo_steward.digest import Sections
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
DIGEST_PROMPT = """Word the steward's daily digest for its owner, who reads it on a phone between other work. The
JSON below holds its sections, one fact a line. Rewrite every line in at most 12 plain words that say
what changed for players and users, or what the owner must do, such as "#221 the homepage is now a game title
screen". Keep each Markdown link and pull request number, and invent nothing. No commit hashes, HTTP codes, internal
names or table jargon.
Keep the sections, their order and the number of lines in each. Answer with the JSON object only.

{facts}"""
SECTIONS = TypeAdapter(Sections)
LINK = re.compile(r"\[[^\]]*\]\([^)]*\)")
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def links(lines: list[str]) -> set[str]:
    return set(LINK.findall("\n".join(lines)))


# a wording keeps every section, line and link of the facts, or the facts stay as they are
def reworded(facts: Sections, answer: str) -> Sections | None:
    try:
        found = SECTIONS.validate_json(FENCE.sub("", answer.strip()))
    except ValidationError:
        return None
    if found.keys() != facts.keys():
        return None
    for name, lines in facts.items():
        said = found[name]
        if len(said) != len(lines) or links(lines) - links(said):
            return None
    return found


class Summaries:
    """What the summary model writes: the summary of a Bugsink issue and the wording of the digest."""

    def __init__(self, options: ClaudeAgentOptions, sessions: Sessions) -> None:
        self.options = options
        self.sessions = sessions

    def __call__(self, issue: Issue) -> str:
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
        summary = self.asked(prompt, f"the summary of {issue.short_id}")
        return plain_summary(issue) if summary is None else summary

    def worded(self, facts: Sections) -> Sections:
        answer = self.asked(DIGEST_PROMPT.format(facts=json.dumps(facts, ensure_ascii=False, indent=1)), "the digest")
        found = None if answer is None else reworded(facts, answer)
        if found is None:
            logger.warning("The digest goes out as plain facts: the summary model gave no wording that keeps them")
            return facts
        return found

    def asked(self, prompt: str, what: str) -> str | None:
        if datetime.now(UTC) < self.sessions.paused_until:
            return None
        try:
            return asyncio.run(work(prompt, self.options, SUMMARY_MINUTES))
        except UsageLimit as limit:
            self.sessions.paused_until = limit.until
            logger.warning(f"{limit}; {what} is written plainly")
            return None
        # a session's end stops every agent process, a summary running beside it included
        except ProcessError as error:
            logger.warning(f"{what} was stopped: {error}")
            return None
