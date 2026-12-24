import asyncio
from datetime import UTC, datetime
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    McpServerConfig,
    Message,
    ResultError,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    query,
)
from loguru import logger

from repo_steward.config import Config
from repo_steward.environment import redacted
from repo_steward.limits import CLAUDE, UsageLimit, limited, pause_until
from repo_steward.repos import ROOT, agent_run

TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep", "Agent", "Skill"]
SKILLS = Path(__file__).with_name("skills")
KANSO = "https://github.com/datenwissenschaften/kanso/releases/latest/download/kanso.zip"
PROJECT_SETTINGS = ".claude"
CLAUDE_AS_AGENT = Path("/usr/local/bin/claude-as-agent")
SECONDS_PER_MINUTE = 60
TOOL_INPUT_SHOWN = 200
MESSAGE_BUFFER_BYTES = 16 * 1024 * 1024
# the agent user and CI before every merge are the boundary; string patterns on Bash or Read only look safe
DENIED = [
    "Edit(**/.claude/**)",
    "Edit(~/.claude/**)",
    "Edit(**/CLAUDE.md)",
    "Edit(**/AGENTS.md)",
]


def options(
    config: Config,
    cwd: Path,
    readable: tuple[Path, ...],
    servers: dict[str, McpServerConfig],
    server_tools: list[str],
) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=config.sessions.model,
        cwd=cwd,
        add_dirs=list(readable),
        tools=TOOLS,
        allowed_tools=[*TOOLS, *server_tools],
        disallowed_tools=DENIED,
        mcp_servers=servers,
        permission_mode="dontAsk",
        setting_sources=["project"],
        skills=sorted(skill.parent.name for skill in (cwd / PROJECT_SETTINGS / SKILLS.name).glob("*/SKILL.md")),
        system_prompt={"type": "preset", "preset": "claude_code"},
        env=config.git.environment(),
        cli_path=CLAUDE_AS_AGENT,
        max_buffer_size=MESSAGE_BUFFER_BYTES,
    )


def answer_options(model: str, cwd: Path) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=model,
        cwd=cwd,
        tools=[],
        allowed_tools=[],
        max_turns=1,
        permission_mode="dontAsk",
        setting_sources=[],
        cli_path=CLAUDE_AS_AGENT,
    )


# kanso comes fresh from its latest release, and the product's skills last, so they may replace a shipped one
def install_skills(skills: Path, product: Path | None, cwd: Path) -> None:
    project = cwd / PROJECT_SETTINGS
    kanso = project / Path(KANSO).name
    agent_run(ROOT, "rm", "--recursive", "--force", "--", str(project))
    agent_run(ROOT, "mkdir", "--", str(project))
    agent_run(ROOT, "cp", "--recursive", "--", str(skills), str(project / SKILLS.name))
    agent_run(ROOT, "curl", "--fail", "--silent", "--show-error", "--location", "--output", str(kanso), KANSO)
    agent_run(ROOT, "unzip", "-q", str(kanso), "-d", str(project / SKILLS.name))
    agent_run(ROOT, "rm", "--", str(kanso))
    if product is not None:
        agent_run(ROOT, "cp", "--recursive", "--", f"{product}/.", str(project / SKILLS.name))


def narrate(message: Message) -> None:
    if isinstance(message, ResultMessage):
        logger.info(f"Session ended: {message.subtype} after {message.num_turns} turns, {message.total_cost_usd} USD")
        return
    if not isinstance(message, AssistantMessage):
        return
    for block in message.content:
        if isinstance(block, TextBlock):
            logger.info(redacted(block.text))
        if isinstance(block, ToolUseBlock):
            logger.info(f"{block.name}: {redacted(str(block.input))[:TOOL_INPUT_SHOWN]}")


async def work(prompt: str, agent_options: ClaudeAgentOptions, minutes: int) -> str | None:
    summary: str | None = None
    limit: UsageLimit | None = None
    try:
        async with asyncio.timeout(minutes * SECONDS_PER_MINUTE):
            async for message in query(prompt=prompt, options=agent_options):
                narrate(message)
                if isinstance(message, ResultMessage) and limited(message):
                    limit = UsageLimit(CLAUDE, pause_until(message, datetime.now(UTC)))
                elif isinstance(message, ResultMessage):
                    summary = message.result
    except TimeoutError:
        logger.warning(f"The session ran out of its {minutes} minutes")
    except ResultError:
        if limit is None:
            raise
    if limit is not None:
        raise limit
    return summary
