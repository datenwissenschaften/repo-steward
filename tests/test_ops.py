import asyncio
from collections.abc import Awaitable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool
from ops_gate.table import load_table

from repo_steward.discord import Channel
from repo_steward.interface.clicks import DiscordClicks
from repo_steward.ops import NO_THREAD, PROPOSED, Ops, propose_tool, tool_names, verb_tool
from repo_steward.proposals import Proposal, Proposals
from tests.conftest import TABLE
from tests.test_inbox import API, CHANNEL, FakeDiscord


class FakeBackend(DiscordClicks):
    def __init__(self) -> None:
        super().__init__("https://api.example.com", "key")
        self.proposed: list[Proposal] = []

    def propose(self, proposal: Proposal) -> None:
        self.proposed.append(proposal)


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


def test_a_verb_tool_still_answers_when_its_thread_is_deleted(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDiscord(monkeypatch, [])
    fake.gone.add(f"{API}/700/messages")
    ssh = FakeSsh(0, "/dev/sda1 90% /")
    ops = Ops(load_table(TABLE), ssh, Channel("token", CHANNEL).inside("700").post)

    answer = called(verb(ops, "disk"), {"host": "main"})

    assert answer == "exit 0\n/dev/sda1 90% /"
    assert [(method, path) for method, path, _ in fake.written()] == [("POST", f"{API}/700/messages")]


def test_a_refusal_is_posted_with_the_gate_reason() -> None:
    ssh = FakeSsh(2, "refused: sshd is not a valid unit\n")
    called(verb(ssh.ops(), "journal"), {"host": "home-lab", "unit": "sshd", "minutes": 60})

    assert ssh.said == ["🖥️ home-lab · journal sshd 60 → refused: sshd is not a valid unit"]


def test_approval_verbs_have_no_tool_and_only_propose_reaches_them() -> None:
    names = tool_names(load_table(TABLE))

    assert {"mcp__ops__disk", "mcp__ops__prune_builder", "mcp__ops__propose_action"} <= set(names)
    assert not {"mcp__ops__retire", "mcp__ops__vacuum_journal", "mcp__ops__restart_guarded"} & set(names)


def test_an_approved_step_sends_the_backend_approval_and_never_shows_it() -> None:
    ssh = FakeSsh(0, "done")
    ssh.ops().send("main", ("vacuum-journal", "500M"), ("approval=1.2.3",))

    assert ssh.commands == [["ssh", "-F", "/ops/ssh_config", "main", "vacuum-journal 500M approval=1.2.3"]]
    assert ssh.said == ["🖥️ main · vacuum-journal 500M → ok"]


def test_a_proposal_needs_a_thread_and_an_approval_verb(tmp_path: Path) -> None:
    ssh = FakeSsh(0, "")
    ops, proposals, backend = ssh.ops(), Proposals(tmp_path), FakeBackend()
    asked = {"host": "main", "verb": "retire", "arguments": "", "reason": "old containers hold 9 GB"}

    assert called(propose_tool(ops, proposals, backend, None), asked) == NO_THREAD
    assert "Only these verbs" in called(propose_tool(ops, proposals, backend, "101"), {**asked, "verb": "disk"})
    odd = {**asked, "verb": "vacuum-journal", "arguments": "500M;id"}
    assert "plain words" in called(propose_tool(ops, proposals, backend, "101"), odd)
    assert called(propose_tool(ops, proposals, backend, "101"), asked) == PROPOSED

    [proposal] = proposals.of("101")
    assert backend.proposed == [proposal]
    assert (proposal.host, proposal.words, proposal.reason) == ("main", ("retire",), "old containers hold 9 GB")
    assert proposals.take(proposal.id) == proposal and proposals.take(proposal.id) is None
    assert ssh.said == ["🧑 Needs the owner: Approve `retire` on main."]


def test_text_posted_from_a_session_is_redacted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakeDiscord(monkeypatch, [])
    monkeypatch.setenv("GITHUB_TOKEN", "redact-me-please")
    ops = Ops(load_table(TABLE), FakeSsh(0, ""), Channel("token", CHANNEL).inside("700").post)
    asked = {"host": "main", "verb": "retire", "arguments": "", "reason": "the token redact-me-please leaked"}
    called(propose_tool(ops, Proposals(tmp_path), FakeBackend(), "700"), asked)
    Channel("token", CHANNEL).edit("1", {"content": "summary: redact-me-please"})

    written = str(fake.written())
    assert "redact-me-please" not in written and written.count("[Filtered]") == 1
