import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from loguru import logger
from ops_gate.gate import WORD
from ops_gate.table import Table, checked_table

from repo_steward.backend import Backend
from repo_steward.bugsink import answer
from repo_steward.console.lifecycle import OWNER_NOTE
from repo_steward.github import MAIN, file_at
from repo_steward.proposals import Proposal, Proposals
from repo_steward.state import new_id

SSH_CONFIG = Path("/ops/ssh_config")
SERVER_NAME = "ops"
PROPOSE = "propose_action"
SSH_SECONDS = 900
SSH_FAILED = 255
TIMED_OUT = 124
OUTPUT_SHOWN = 12000
REFUSAL = "refused: "
NO_THREAD = (
    "This run has no thread in the console, so nothing can be proposed; name the step and its reason in the report."
)
PROPOSED = "The owner sees Approve and Deny on this item's card: Approve runs it once, Deny means it never runs."

Runner = Callable[[list[str]], tuple[int, str]]
Say = Callable[[str], object]


def ssh_run(command: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=SSH_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return TIMED_OUT, f"timed out after {SSH_SECONDS} seconds"
    return done.returncode, done.stdout + done.stderr


def outcome(code: int, output: str) -> str:
    if output.startswith(REFUSAL):
        return output.splitlines()[0]
    if code == SSH_FAILED:
        return "ssh failed"
    return "ok" if code == 0 else f"exit {code}"


def tool_name(verb: str) -> str:
    return verb.replace("-", "_")


def tool_names(table: Table) -> list[str]:
    verbs = [verb for verb, entry in table["verbs"].items() if entry["class"] != "approval"]
    return [f"mcp__{SERVER_NAME}__{name}" for name in [*map(tool_name, verbs), PROPOSE]]


class Ops:
    def __init__(self, table: Table, run: Runner, say: Say) -> None:
        self.table = table
        self.run = run
        self.say = say

    def send(self, host: str, words: tuple[str, ...], token: tuple[str, ...]) -> tuple[int, str]:
        if host not in self.table["hosts"]:
            raise ValueError(f"{host} is not one of {self.table['hosts']}")
        code, output = self.run(["ssh", "-F", str(SSH_CONFIG), host, " ".join([*words, *token])])
        shown = f"🖥️ {host} · {' '.join(words)} → {outcome(code, output)}"
        logger.info(shown)
        self.say(shown)
        return code, output[-OUTPUT_SHOWN:]

    def call(self, host: str, words: tuple[str, ...]) -> tuple[int, str]:
        return self.send(host, words, ())


def proposal_problem(table: Table, host: str, words: tuple[str, ...]) -> str | None:
    if host not in table["hosts"]:
        return f"{host} is not one of {table['hosts']}"
    if not words or words[0] not in table["verbs"] or table["verbs"][words[0]]["class"] != "approval":
        approvals = [verb for verb, entry in table["verbs"].items() if entry["class"] == "approval"]
        return f"Only these verbs need an approval: {approvals}"
    if len(words) - 1 != len(table["verbs"][words[0]]["arguments"]) or not all(map(WORD.fullmatch, words)):
        return f"{words[0]} takes the arguments {table['verbs'][words[0]]['arguments']} as plain words"
    return None


def verb_tool(ops: Ops, verb: str, entry: dict[str, Any]) -> SdkMcpTool[Any]:
    kinds = {name: int if ops.table["arguments"][name]["kind"] == "integer" else str for name in entry["arguments"]}
    limit = ops.table["limits"][entry["limit"]]
    about = f"{entry['about']} Host: one of {ops.table['hosts']}. At most {limit['calls']} {entry['limit']} an hour."

    async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
        words = (verb, *(str(arguments[name]) for name in entry["arguments"]))
        code, output = ops.call(arguments["host"], words)
        return answer(f"exit {code}\n{output}")

    return tool(tool_name(verb), about, {"host": str, **kinds})(handle)


def propose_tool(ops: Ops, proposals: Proposals, backend: Backend, thread: str | None) -> SdkMcpTool[Any]:
    async def propose(arguments: dict[str, Any]) -> dict[str, Any]:
        host, words = arguments["host"], (arguments["verb"], *arguments["arguments"].split())
        if thread is None:
            return answer(NO_THREAD)
        if (problem := proposal_problem(ops.table, host, words)) is not None:
            return answer(problem)
        proposal = Proposal(new_id(), thread, host, words, arguments["reason"])
        backend.propose(proposal)
        proposals.add(proposal)
        ops.say(OWNER_NOTE.format(reason=f"Approve `{' '.join(words)}` on {host}."))
        return answer(PROPOSED)

    about = "Ask the owner to approve one destructive or config-changing step; it runs once on their click."
    return tool(PROPOSE, about, {"host": str, "verb": str, "arguments": str, "reason": str})(propose)


def ops_server(ops: Ops, proposals: Proposals, backend: Backend, thread: str | None) -> McpSdkServerConfig:
    verbs = [verb_tool(ops, verb, entry) for verb, entry in ops.table["verbs"].items() if entry["class"] != "approval"]
    return create_sdk_mcp_server(name=SERVER_NAME, tools=[*verbs, propose_tool(ops, proposals, backend, thread)])


def merged_table(token: str, repository: str, path: str) -> Table:
    text = file_at(token, repository, path, MAIN)
    if text is None:
        raise RuntimeError(f"{repository} has no {path} on {MAIN}")
    return checked_table(tomllib.loads(text))


def host_ops(table: Table, say: Say) -> Ops:
    return Ops(table, ssh_run, say)
