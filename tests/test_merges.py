import hashlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from repo_steward import merges
from repo_steward.config import QuietWindows
from repo_steward.enablings import NEEDS_ENABLE
from repo_steward.inbox import Inbox
from repo_steward.interface.cards import Comment
from repo_steward.interface.histories import Histories
from repo_steward.interface.lifecycle import MERGED_NOTE, RED_NOTE
from repo_steward.merges import OWNER_MERGE_NOTE, Merges
from repo_steward.proposals import ENABLE, Proposals
from repo_steward.reviews import APPROVED
from tests.conftest import TABLE, example
from tests.test_inbox import OWNER, PULL_REQUEST, FakeDiscord, inbox, posted, said

REPOSITORY = "RetroSpeedLab/retro-speedlab-core"
HEAD = {"sha": "abc123", "ref": "maintainer/2026-11-24T1500"}
APPROVAL = APPROVED.format(reviewer="Codex", commit="abc123")
MERGED_COMMIT = "0123456789abcdef0123456789abcdef01234567"
PULL = {
    "number": 7,
    "html_url": PULL_REQUEST,
    "base": {"sha": "fed987"},
    "head": HEAD,
    "body": f"Fixed.\n\n{APPROVAL}: the fix is right.",
}
VACUUM = "vacuum-journal (`/usr/bin/journalctl --vacuum-size={size}`)"
RED = {"name": "CI", "conclusion": "failure", "html_url": "https://github.com/x/runs/1"}
GREEN = {"name": "CI", "conclusion": "success", "html_url": "https://github.com/x/runs/2"}


class FakeGithub:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, runs: list[dict[str, Any]]) -> None:
        self.runs = runs
        self.pull: dict[str, Any] = PULL
        self.merged: list[int] = []
        self.deleted: list[str] = []
        monkeypatch.setattr(merges, "own_pulls", self.own_pulls)
        monkeypatch.setattr(merges, "workflow_runs", self.workflow_runs)
        monkeypatch.setattr(merges, "merge", self.merge)
        monkeypatch.setattr(merges, "delete_branch", self.delete_branch)
        monkeypatch.setattr(merges, "file_at", self.file_at)
        monkeypatch.setattr(merges, "failure_logs", self.failure_logs)
        monkeypatch.setattr(merges, "pull_files", self.pull_files)
        monkeypatch.setattr(merges, "close_pull", self.close_pull)
        self.closed: list[int] = []
        self.tables: dict[str, str | None] = {"fed987": None, MERGED_COMMIT: None}
        self.files = ["src/retrospeedlab/games/keytooth/hud.py"]

    def close_pull(self, token: str, repository: str, number: int) -> None:
        self.closed.append(number)

    def pull_files(self, token: str, repository: str, number: int) -> list[str]:
        return self.files

    def file_at(self, token: str, repository: str, path: str, ref: str) -> str | None:
        return self.tables[ref]

    def failure_logs(self, token: str, repository: str, runs: list[dict[str, Any]]) -> str:
        return f"{repository}: E   java.lang.OutOfMemoryError: Java heap space"

    def own_pulls(self, token: str, repository: str, prefix: str) -> list[dict[str, Any]]:
        return [self.pull]

    def workflow_runs(self, token: str, repository: str, sha: str) -> list[dict[str, Any]]:
        return self.runs

    def merge(self, token: str, repository: str, pull: dict[str, Any]) -> str | None:
        self.merged.append(pull["number"])
        return MERGED_COMMIT

    def delete_branch(self, token: str, repository: str, branch: str) -> None:
        self.deleted.append(branch)


def held(start: datetime) -> QuietWindows:
    return QuietWindows.model_validate({"starts": [start.time().isoformat()], "minutes": 45})


def watcher(tmp_path: Path, quiet: QuietWindows) -> tuple[Inbox, Merges]:
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.open("101", "Make the HUD clock bigger", False)
    histories = Histories(owner_inbox.channel, OWNER, "token")
    histories.read["101"] = ("150", (Comment("Maintainer", f"Pull request: <{PULL_REQUEST}>\nDone."),))
    repository = example().repository.model_copy(update={"name": REPOSITORY})
    proposals = Proposals(tmp_path / "proposals")
    return owner_inbox, Merges(owner_inbox, histories, repository, "deploy/ops/verbs.toml", quiet, "token", proposals)


def checked(watch: Merges) -> None:
    watch.due = datetime.now(UTC)
    watch.poll()


def test_a_green_pull_request_is_squash_merged_its_branch_deleted_and_its_thread_told(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    assert (github.merged, github.deleted) == ([7], ["maintainer/2026-11-24T1500"])
    assert said("101", MERGED_NOTE.format(url=PULL_REQUEST)) in fake.written()


def test_a_red_pull_request_goes_back_to_work_once_in_its_thread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [RED])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)
    owner_inbox.state.pending = []
    checked(watch)

    note = RED_NOTE.format(url=PULL_REQUEST, runs="CI https://github.com/x/runs/1")
    assert [call for call in fake.written() if call == said("101", note)] == [said("101", note)]
    assert github.merged == []
    assert (github.closed, github.deleted) == ([7], ["maintainer/2026-11-24T1500"])


def test_a_red_pull_request_queues_its_thread_with_the_failure_and_its_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    FakeGithub(monkeypatch, [RED])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    [request] = owner_inbox.state.pending
    assert (request.thread, request.text.splitlines()[0]) == ("101", "Make the HUD clock bigger")
    assert "failed CI: CI https://github.com/x/runs/1" in request.text
    assert f"{REPOSITORY}: E   java.lang.OutOfMemoryError: Java heap space" in request.text
    assert "fix the tests or the CI setup instead" in request.text


def test_a_quiet_window_holds_the_merge_until_it_ends(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(minutes=10)))
    checked(watch)
    assert github.merged == []
    watch.quiet = held(datetime.now(UTC) - timedelta(minutes=50))
    checked(watch)

    assert github.merged == [7]


def test_a_merge_that_changes_the_ops_table_asks_the_owner_to_enable_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    before = TABLE.read_text(encoding="utf-8")
    after = before.replace('"200M", "500M", "1G"', '"200M", "500M", "1G", "2G"')
    github.tables = {"fed987": before, MERGED_COMMIT: after}
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    assert said("101", NEEDS_ENABLE.format(verbs=VACUUM, hosts="main, home-lab")) in fake.written()
    [proposal] = watch.proposals.of("101")
    assert (proposal.host, proposal.reason) == ("main, home-lab", VACUUM)
    assert proposal.words == (ENABLE, MERGED_COMMIT[:16], hashlib.sha256(after.encode()).hexdigest())


def test_a_green_pull_request_that_claude_approved_is_merged_like_one_codex_approved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    github.pull = {**PULL, "body": f"Fixed.\n\n{APPROVED.format(reviewer='Claude', commit='abc123')}: right."}
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    assert github.merged == [7]


def test_a_green_pull_request_without_the_codex_approval_of_its_head_is_not_merged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    github.pull = {**PULL, "head": {**HEAD, "sha": "def456"}}
    checked(watch)
    github.pull = {**PULL, "body": None}
    checked(watch)

    assert github.merged == []


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "deploy/autodeploy/autodeploy.sh",
        "src/retrospeedlab/backend/maintainer/router.py",
        "AGENTS.md",
        ".agents/skills/kanso/SKILL.md",
        ".claude/settings.json",
    ],
)
def test_a_green_approved_pull_request_touching_the_owners_files_waits_for_the_owner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str
) -> None:
    fake = FakeDiscord(monkeypatch, [posted("101", OWNER, "Make the HUD clock bigger")])
    github = FakeGithub(monkeypatch, [GREEN])
    github.files = ["src/retrospeedlab/games/keytooth/hud.py", path]
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)
    checked(watch)

    note = said("101", OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=path))
    assert github.merged == []
    assert [call for call in fake.written() if call == note] == [note]
