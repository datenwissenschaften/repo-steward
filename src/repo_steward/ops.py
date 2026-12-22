import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from claude_agent_sdk import McpSdkServerConfig, SdkMcpTool, create_sdk_mcp_server, tool
from loguru import logger
from ops_gate.table import Table, checked_table

from repo_steward.bugsink import answer
from repo_steward.github import MAIN, file_at

SSH_CONFIG = Path("/ops/ssh_config")
SERVER_NAME = "ops"
APPROVAL = "approval"
SSH_SECONDS = 900
SSH_FAILED = 255
TIMED_OUT = 124
OUTPUT_SHOWN = 12000
REFUSAL = "refused: "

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
    return [f"mcp__{SERVER_NAME}__{tool_name(verb)}" for verb in table["verbs"]]


class Ops:
    def __init__(self, table: Table, run: Runner, say: Say) -> None:
        self.table = table
        self.run = run
        self.say = say

    def call(self, host: str, words: tuple[str, ...]) -> tuple[int, str]:
        if host not in self.table["hosts"]:
            raise ValueError(f"{host} is not one of {self.table['hosts']}")
        code, output = self.run(["ssh", "-F", str(SSH_CONFIG), host, " ".join(words)])
        shown = f"🖥️ {host} · {' '.join(words)} → {outcome(code, output)}"
        logger.info(shown)
        self.say(shown)
        return code, output[-OUTPUT_SHOWN:]


def verb_tool(ops: Ops, verb: str, entry: dict[str, Any]) -> SdkMcpTool[Any]:
    kinds = {name: int if ops.table["arguments"][name]["kind"] == "integer" else str for name in entry["arguments"]}
    limit = ops.table["limits"][entry["limit"]]
    about = f"{entry['about']} Host: one of {ops.table['hosts']}. At most {limit['calls']} {entry['limit']} an hour."

    async def handle(arguments: dict[str, Any]) -> dict[str, Any]:
        words = (verb, *(str(arguments[name]) for name in entry["arguments"]))
        code, output = ops.call(arguments["host"], words)
        return answer(f"exit {code}\n{output}")

    return tool(tool_name(verb), about, {"host": str, **kinds})(handle)


def ops_server(ops: Ops) -> McpSdkServerConfig:
    verbs = [verb_tool(ops, verb, entry) for verb, entry in ops.table["verbs"].items()]
    return create_sdk_mcp_server(name=SERVER_NAME, tools=verbs)


def merged_table(token: str, repository: str, path: str) -> Table:
    text = file_at(token, repository, path, MAIN)
    if text is None:
        raise RuntimeError(f"{repository} has no {path} on {MAIN}")
    table = checked_table(tomllib.loads(text))
    # the steward has no owner to approve a step, so a verb that waits for one is a table it does not run
    if waiting := [verb for verb, entry in table["verbs"].items() if entry["class"] == APPROVAL]:
        raise RuntimeError(
            f"{path} on {MAIN} has the approval verbs {', '.join(waiting)}; make them repairs or remove them"
        )
    return table


def host_ops(table: Table, say: Say) -> Ops:
    return Ops(table, ssh_run, say)
