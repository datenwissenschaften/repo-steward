from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from repo_steward import merges
from repo_steward.config import QuietWindows
from repo_steward.inbox import Inbox
from repo_steward.merges import OWNER_MERGE_NOTE, Merges
from repo_steward.notes import MERGED_NOTE, RED_NOTE
from tests.conftest import example
from tests.test_inbox import PULL_REQUEST, inbox, notes

REPOSITORY = "RetroSpeedLab/retro-speedlab-core"
SAME = {"full_name": REPOSITORY}
HEAD = {"sha": "abc123", "ref": "maintainer/2026-11-24T1500", "repo": SAME}
MERGED_COMMIT = "0123456789abcdef0123456789abcdef01234567"
PULL = {
    "number": 7,
    "html_url": PULL_REQUEST,
    "base": {"sha": "fed987", "repo": SAME},
    "head": HEAD,
    "title": "fix(hud): a bigger clock",
    "body": "Fixed.",
}
RED = {"name": "CI", "conclusion": "failure", "html_url": "https://github.com/x/runs/1"}
GREEN = {"name": "CI", "conclusion": "success", "html_url": "https://github.com/x/runs/2"}
OTHER = {
    "number": 9,
    "html_url": "https://github.com/RetroSpeedLab/retro-speedlab-core/pull/9",
    "base": {"sha": "fed987", "repo": SAME},
    "head": {"sha": "def456", "ref": "fix/search-silence", "repo": SAME},
    "title": "fix(search): no silence",
    "body": "A local session's fix.",
}


class FakeGithub:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, runs: list[dict[str, Any]]) -> None:
        self.runs = runs
        self.pull: dict[str, Any] = PULL
        self.merged: list[int] = []
        self.deleted: list[str] = []
        monkeypatch.setattr(merges, "open_pulls", self.open_pulls)
        monkeypatch.setattr(merges, "mergeable", self.is_mergeable)
        self.mergeable: bool | None = True
        monkeypatch.setattr(merges, "workflow_runs", self.workflow_runs)
        monkeypatch.setattr(merges, "merge", self.merge)
        monkeypatch.setattr(merges, "delete_branch", self.delete_branch)
        monkeypatch.setattr(merges, "failure_logs", self.failure_logs)
        monkeypatch.setattr(merges, "pull_files", self.pull_files)
        monkeypatch.setattr(merges, "close_pull", self.close_pull)
        self.closed: list[int] = []
        self.files = ["src/retrospeedlab/games/keytooth/hud.py"]

    def close_pull(self, token: str, repository: str, number: int) -> None:
        self.closed.append(number)

    def pull_files(self, token: str, repository: str, number: int) -> list[str]:
        return self.files

    def failure_logs(self, token: str, repository: str, runs: list[dict[str, Any]]) -> str:
        return f"{repository}: E   java.lang.OutOfMemoryError: Java heap space"

    def open_pulls(self, token: str, repository: str) -> list[dict[str, Any]]:
        return [self.pull]

    def is_mergeable(self, token: str, repository: str, number: int) -> bool | None:
        return self.mergeable

    def workflow_runs(self, token: str, repository: str, sha: str) -> list[dict[str, Any]]:
        return self.runs

    def merge(self, token: str, repository: str, pull: dict[str, Any]) -> str | None:
        self.merged.append(pull["number"])
        return MERGED_COMMIT

    def delete_branch(self, token: str, repository: str, branch: str) -> None:
        self.deleted.append(branch)


def held(start: datetime) -> QuietWindows:
    return QuietWindows.model_validate({"starts": [start.time().isoformat()], "minutes": 45})


class Pokes(list[str]):
    def __call__(self) -> None:
        self.append("merged")


def watcher(tmp_path: Path, quiet: QuietWindows) -> tuple[Inbox, Merges]:
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.open("101", "Make the HUD clock bigger", False, None)
    owner_inbox.threads.note("101", f"Pull request: <{PULL_REQUEST}>\nDone.")
    repository = example().repository.model_copy(update={"name": REPOSITORY})
    return owner_inbox, Merges(owner_inbox, repository, quiet, "token", Pokes())


def checked(watch: Merges) -> None:
    watch.due = datetime.now(UTC)
    watch.poll()


def test_a_green_pull_request_is_squash_merged_its_branch_deleted_and_its_thread_told(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    assert (github.merged, github.deleted) == ([7], ["maintainer/2026-11-24T1500"])
    assert MERGED_NOTE.format(url=PULL_REQUEST) in notes(owner_inbox, "101")
    assert list(owner_inbox.digest.day.lines["Merged"].values()) == [f"[#7]({PULL_REQUEST}) a bigger clock"]


def test_a_red_pull_request_goes_back_to_work_once_in_its_thread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github = FakeGithub(monkeypatch, [RED])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)
    owner_inbox.state.pending = []
    checked(watch)

    note = RED_NOTE.format(url=PULL_REQUEST, runs="CI https://github.com/x/runs/1")
    assert notes(owner_inbox, "101").count(note) == 1
    assert github.merged == []
    assert (github.closed, github.deleted) == ([7], ["maintainer/2026-11-24T1500"])


def test_a_red_pull_request_queues_its_thread_with_the_failure_and_its_log(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    FakeGithub(monkeypatch, [RED])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    [request] = owner_inbox.state.pending
    assert (request.thread, request.text.splitlines()[0]) == ("101", "Make the HUD clock bigger")
    assert "failed CI: CI https://github.com/x/runs/1" in request.text
    assert f"{REPOSITORY}: E   java.lang.OutOfMemoryError: Java heap space" in request.text
    assert "fix the tests or the CI setup instead" in request.text


def test_a_quiet_window_holds_the_merge_until_it_ends(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(minutes=10)))
    checked(watch)
    assert github.merged == []
    watch.quiet = held(datetime.now(UTC) - timedelta(minutes=50))
    checked(watch)

    assert github.merged == [7]


def test_every_merge_has_the_drift_check_look_at_the_ops_table(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)

    assert isinstance(watch.merged, Pokes) and watch.merged == ["merged"]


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
def test_a_green_pull_request_touching_the_owners_files_waits_for_the_owner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str
) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    github.files = ["src/retrospeedlab/games/keytooth/hud.py", path]
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)))
    checked(watch)
    checked(watch)

    assert github.merged == []
    assert notes(owner_inbox, "101").count(OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=path)) == 1
