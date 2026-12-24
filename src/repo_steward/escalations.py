from collections.abc import Callable
from typing import Any

import httpx
from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from loguru import logger

from repo_steward.bugsink import answer
from repo_steward.discord import Channel

SERVER_NAME = "owner"
TOOL_NAME = "escalate"
ALLOWED_TOOLS = [f"mcp__{SERVER_NAME}__{TOOL_NAME}"]
KINDS = {"outage": "🚨 Outage", "money_or_account": "💳 Money or account", "security": "🔐 Security"}
ABOUT = (
    "Mention the owner in their Discord channel, the only way to reach them. Only for: kind `outage`, a public outage "
    "over 15 minutes you cannot fix; `money_or_account`, anything that needs money, an account, a login or a "
    "registrar; `security`, a security incident. `what` says in plain words what happened, in at most 12; `step` is "
    "the one step only the owner can take, in plain words, with a link only when the owner must click it, such as "
    "`Renew it here: <link>`. No commit hashes, HTTP codes or internal names, and never a bypass of a branch rule or "
    "other protection."
)
# one line, the kind, what happened and the one step: the owner reads it on a phone between other work
MENTION = "{kind}: {what} {step}"
TOLD = "The owner is mentioned in their channel."
UNKNOWN = "No escalation: kind is one of {kinds}. Decide anything else yourself and say so in your answer."

# what a session's mention is kept with, so it goes once its work is done
Mentioned = Callable[[str], None]


def escalated(channel: Channel, kind: str, what: str, step: str) -> str | None:
    if kind not in KINDS:
        return None
    logger.warning(f"Escalated to the owner, {kind}: {what} {step}")
    return channel.mention(MENTION.format(kind=KINDS[kind], what=what.strip(), step=step.strip()))


def escalate_tool(channel: Channel, mentioned: Mentioned) -> SdkMcpTool[Any]:
    async def escalate(arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            message = escalated(channel, arguments["kind"], arguments["what"], arguments["step"])
        except httpx.HTTPError as error:
            return answer(f"Discord did not take the escalation: {error!r}")
        if message is None:
            return answer(UNKNOWN.format(kinds=", ".join(KINDS)))
        mentioned(message)
        return answer(TOLD)

    return tool(TOOL_NAME, ABOUT, {"kind": str, "what": str, "step": str})(escalate)


def escalation_server(channel: Channel, mentioned: Mentioned) -> McpSdkServerConfig:
    return create_sdk_mcp_server(name=SERVER_NAME, tools=[escalate_tool(channel, mentioned)])
