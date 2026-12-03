from datetime import UTC, datetime
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions

from repo_steward import reviews
from repo_steward.issues import Shown, code_issue
from repo_steward.limits import UsageLimit
from repo_steward.repos import Repo
from repo_steward.reviews import claude_review
from repo_steward.state import ALERT, OWNER_REQUEST, Request

SERVER = ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-")

COMMIT = "abc1234def5678"


def reviewed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, said: str | None) -> tuple[reviews.Verdict, list[str]]:
    asked: list[str] = []

    async def work(prompt: str, options: ClaudeAgentOptions, minutes: int) -> str | None:
        assert options.tools == [] and options.max_turns == 1 and options.setting_sources == []
        asked.append(prompt)
        if said == "limited":
            raise UsageLimit("Claude", datetime.now(UTC))
        return said

    def diff(repo: Repo, *arguments: str) -> str:
        return "+fixed\n"

    monkeypatch.setattr(reviews, "work", work)
    monkeypatch.setattr(reviews, "agent_git", diff)
    checkout = Repo("RetroSpeedLab/retro-speedlab-backend", tmp_path, tmp_path / "m", "AGENTS.md", ())
    return claude_review("opus", checkout, COMMIT, "Fixed the button."), asked


def test_claude_reviews_what_codex_wrote_and_only_its_json_approval_counts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    approved, [prompt] = reviewed(monkeypatch, tmp_path, '```json\n{"verdict": "APPROVE", "reason": "Right."}\n```')
    rejected, _ = reviewed(monkeypatch, tmp_path, '{"verdict": "REJECT", "reason": "Untested."}')
    unclear, _ = reviewed(monkeypatch, tmp_path, "Looks fine to me.")
    silent, _ = reviewed(monkeypatch, tmp_path, None)

    assert "maintainer's Codex session" in prompt and "+fixed" in prompt and COMMIT in prompt
    assert (approved.reviewer, approved.approved, approved.reason) == ("Claude", True, "Right.")
    assert (rejected.approved, rejected.reason) == (False, "Untested.")
    assert not unclear.approved and not silent.approved
    with pytest.raises(UsageLimit):
        reviewed(monkeypatch, tmp_path, "limited")


def test_only_an_alert_of_a_code_component_is_a_coding_fix() -> None:
    shown = {
        "b1": Shown("700", "700", "RETRO-SPEEDLAB-BACKEND-493", "ValueError", "error", "s"),
        "o1": Shown("800", "800", "RETRO-SPEEDLAB-OPS-14", "Spark stream lag", "error", "s"),
        "i1": Shown("850", "850", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-2", "Vaultwarden new device", "error", "s"),
    }

    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "700", "700", "Fix it"),
        )
        == "b1"
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "800", "800", "Fix it"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "850", "850", "Fix it"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(OWNER_REQUEST, "701", "700", "It is the disk"),
        )
        is None
    )
    assert (
        code_issue(
            shown,
            ("RETRO-SPEEDLAB-OPS-", "DATENWISSENSCHAFTEN-INFRASTRUCTURE-"),
            Request(ALERT, "900", "900", "Fix it"),
        )
        is None
    )
