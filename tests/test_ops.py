import asyncio
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool
from ops_gate.table import load_table

from repo_steward import ops
from repo_steward.ops import Ops, merged_table, tool_names, verb_tool
from tests.conftest import TABLE
from tests.test_inbox import inbox


class FakeSsh:
    def __init__(self, code: int, output: str) -> None:
        self.answer = (code, output)
        self.commands: list[list[str]] = []
        self.said: list[str] = []

    def __call__(self, command: list[str]) -> tuple[int, str]:
        self.commands.append(command)
        return self.answer

    def ops(self) -> Ops:
        return Ops(load_table(TABLE), self, self.said.append)


async def awaited(result: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    return await result


def called(shown: SdkMcpTool[Any], arguments: dict[str, Any]) -> str:
    return str(asyncio.run(awaited(shown.handler(arguments)))["content"][0]["text"])


def verb(ops: Ops, name: str) -> SdkMcpTool[Any]:
    return verb_tool(ops, name, ops.table["verbs"][name])


def test_a_verb_tool_sends_exactly_its_gate_command_and_posts_one_line() -> None:
    ssh = FakeSsh(0, "$ /usr/bin/dokku logs retro-speedlab-backend --num 50\nready")
    answer = called(verb(ssh.ops(), "app-logs"), {"host": "main", "app": "retro-speedlab-backend", "lines": 50})

    assert ssh.commands == [["ssh", "-F", "/ops/ssh_config", "main", "app-logs retro-speedlab-backend 50"]]
    assert ssh.said == ["🖥️ main · app-logs retro-speedlab-backend 50 → ok"]
    assert answer.startswith("exit 0\n$ /usr/bin/dokku logs")


def test_a_verb_tool_still_answers_when_its_thread_is_dismissed(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    ssh = FakeSsh(0, "/dev/sda1 90% /")
    ops = Ops(load_table(TABLE), ssh, lambda text: owner_inbox.threads.note("700", text))

    answer = called(verb(ops, "disk"), {"host": "main"})

    assert answer == "exit 0\n/dev/sda1 90% /"
    assert owner_inbox.threads.known == {}


def test_a_refusal_is_posted_with_the_gate_reason() -> None:
    ssh = FakeSsh(2, "refused: sshd is not a valid unit\n")
    called(verb(ssh.ops(), "journal"), {"host": "home-lab", "unit": "sshd", "minutes": 60})

    assert ssh.said == ["🖥️ home-lab · journal sshd 60 → refused: sshd is not a valid unit"]


def test_every_verb_of_the_table_is_a_tool() -> None:
    names = tool_names(load_table(TABLE))

    assert {"mcp__ops__disk", "mcp__ops__prune_builder", "mcp__ops__restart_guarded"} <= set(names)
    assert len(names) == len(load_table(TABLE)["verbs"])


def test_a_table_with_a_verb_that_waits_for_an_approval_stops_the_steward(monkeypatch: pytest.MonkeyPatch) -> None:
    waiting = TABLE.read_text(encoding="utf-8").replace(
        '[verbs.retire]\nclass = "repair"\nlimit = "repairs"',
        '[verbs.retire]\nclass = "approval"\nlimit = "approvals"',
    )
    waiting += "\n[limits.approvals]\ncalls = 6\nseconds = 3600\n"
    monkeypatch.setattr(ops, "file_at", lambda token, repository, path, ref: waiting)

    with pytest.raises(RuntimeError, match="approval verbs retire"):
        merged_table("token", "datenwissenschaften/retro-speedlab-suite", "deploy/ops/verbs.toml")


def test_text_shown_from_a_session_is_redacted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "redact-me-please")
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.open("700", "Check redact-me-please", False, None)
    owner_inbox.threads.note("700", "the token redact-me-please leaked")

    shown = str(owner_inbox.state)
    assert "redact-me-please" not in shown and shown.count("[Filtered]") == 2
