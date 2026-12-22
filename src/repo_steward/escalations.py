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
    "registrar; `security`, a security incident. Say in `text` what happened and the one step only the owner can take."
)
TOLD = "The owner is mentioned in their channel."
UNKNOWN = "No escalation: kind is one of {kinds}. Decide anything else yourself and say so in your answer."


def escalated(channel: Channel, kind: str, text: str) -> str:
    if kind not in KINDS:
        return UNKNOWN.format(kinds=", ".join(KINDS))
    channel.mention(f"{KINDS[kind]}: {text}")
    logger.warning(f"Escalated to the owner, {kind}: {text}")
    return TOLD


def escalate_tool(channel: Channel) -> SdkMcpTool[Any]:
    async def escalate(arguments: dict[str, Any]) -> dict[str, Any]:
        try:
            return answer(escalated(channel, arguments["kind"], arguments["text"]))
        except httpx.HTTPError as error:
            return answer(f"Discord did not take the escalation: {error!r}")

    return tool(TOOL_NAME, ABOUT, {"kind": str, "text": str})(escalate)


def escalation_server(channel: Channel) -> McpSdkServerConfig:
    return create_sdk_mcp_server(name=SERVER_NAME, tools=[escalate_tool(channel)])
