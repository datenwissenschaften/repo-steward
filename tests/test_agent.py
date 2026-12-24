import asyncio
import zipfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ResultError, ResultMessage

from repo_steward import agent, repos
from repo_steward.agent import DENIED, install_skills, options, work
from repo_steward.config import Config
from repo_steward.limits import UsageLimit


def released_kanso(tmp_path: Path) -> Path:
    archive = tmp_path / "kanso.zip"
    with zipfile.ZipFile(archive, "w") as release:
        release.writestr("kanso/SKILL.md", "Test first, then the smallest change.")
    return archive


def test_the_session_gets_exactly_the_shipped_skills_and_the_latest_kanso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repos, "AS_AGENT", ())
    monkeypatch.setattr(agent, "KANSO", released_kanso(tmp_path).as_uri())
    skills = tmp_path / "skills"
    (skills / "fix-a-bug").mkdir(parents=True)
    (skills / "fix-a-bug" / "SKILL.md").write_text("Find the root cause.", encoding="utf-8")
    cwd = tmp_path / "repos"
    (cwd / ".claude" / "skills" / "removed").mkdir(parents=True)
    (cwd / ".claude" / "skills" / "removed" / "SKILL.md").write_text("Gone.", encoding="utf-8")
    (cwd / ".claude" / "settings.json").write_text('{"permissions": {"allow": ["WebFetch"]}}', encoding="utf-8")

    install_skills(skills, None, cwd)

    installed = sorted(path.relative_to(cwd).as_posix() for path in (cwd / ".claude").rglob("*"))
    assert installed == [
        ".claude/skills",
        ".claude/skills/fix-a-bug",
        ".claude/skills/fix-a-bug/SKILL.md",
        ".claude/skills/kanso",
        ".claude/skills/kanso/SKILL.md",
    ]
    assert (cwd / ".claude" / "skills" / "fix-a-bug" / "SKILL.md").read_text(encoding="utf-8") == "Find the root cause."
    assert (cwd / ".claude" / "skills" / "kanso" / "SKILL.md").read_text(encoding="utf-8").startswith("Test first")


def test_a_session_without_kanso_never_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repos, "AS_AGENT", ())
    monkeypatch.setattr(agent, "KANSO", (tmp_path / "missing.zip").as_uri())
    skills = tmp_path / "skills"
    skills.mkdir()
    (tmp_path / "repos").mkdir()

    with pytest.raises(RuntimeError, match="curl"):
        install_skills(skills, None, tmp_path / "repos")


def test_a_usage_limit_ends_the_session_with_its_reset(monkeypatch: pytest.MonkeyPatch) -> None:
    text = "You've hit your weekly limit · resets Nov 24, 3am (UTC)"

    async def limited(prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Any]:
        yield ResultMessage("success", 1, 1, True, 1, "s", result=text)
        raise ResultError(text, data={"result": text})

    monkeypatch.setattr(agent, "query", limited)

    with pytest.raises(UsageLimit) as limit:
        asyncio.run(work("Fix it", ClaudeAgentOptions(), 1))
    assert f"{limit.value.until:%m-%d %H:%M}" == "11-24 03:05"


def test_the_session_may_never_touch_settings_or_read_secrets(tmp_path: Path, config: Config) -> None:
    session = options(config, tmp_path, (), {}, [])

    assert session.disallowed_tools == DENIED
    assert {"Edit(**/.claude/**)", "Edit(**/AGENTS.md)"} <= set(DENIED)
    assert all(rule.startswith("Edit(") for rule in DENIED)
