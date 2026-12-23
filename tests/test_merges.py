from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from repo_steward import merges, reviews
from repo_steward.config import QuietWindows
from repo_steward.inbox import Inbox
from repo_steward.merges import Merges
from repo_steward.notes import MERGED_NOTE, RED_NOTE
from repo_steward.reviews import OWNER_MERGE_NOTE, UNREVIEWED, Reviews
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
DIFF = "diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml\n+      run: pytest\n"
APPROVES = ("sh", "-c", "grep -q 'run: pytest' && printf 'APPROVE\nThe guard holds.'")
OBJECTS = ("sh", "-c", "cat > /dev/null; printf 'OBJECT\nThe guard is gone.'")
CANNOT = ("false",)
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
        self.open = True
        self.merged: list[int] = []
        self.deleted: list[str] = []
        monkeypatch.setattr(merges, "open_pulls", self.open_pulls)
        monkeypatch.setattr(merges, "mergeable", self.is_mergeable)
        self.mergeable: bool | None = True
        monkeypatch.setattr(merges, "workflow_runs", self.workflow_runs)
        monkeypatch.setattr(merges, "merge", self.merge)
        monkeypatch.setattr(merges, "delete_branch", self.delete_branch)
        monkeypatch.setattr(merges, "failure_logs", self.failure_logs)
        monkeypatch.setattr(merges, "close_pull", self.close_pull)
        monkeypatch.setattr(reviews, "pull_files", self.pull_files)
        monkeypatch.setattr(reviews, "pull_diff", self.pull_diff)
        monkeypatch.setattr(reviews, "comment", self.comment)
        monkeypatch.setattr(reviews, "close_pull", self.close_pull)
        monkeypatch.setattr(reviews, "delete_branch", self.delete_branch)
        self.comments: list[tuple[int, str]] = []
        self.closed: list[int] = []
        self.files = ["src/retrospeedlab/games/keytooth/hud.py"]

    def close_pull(self, token: str, repository: str, number: int) -> None:
        self.closed.append(number)

    def pull_files(self, token: str, repository: str, number: int) -> list[str]:
        return self.files

    def pull_diff(self, token: str, repository: str, number: int) -> str:
        return DIFF

    def comment(self, token: str, repository: str, number: int, body: str) -> None:
        self.comments.append((number, body))

    def failure_logs(self, token: str, repository: str, runs: list[dict[str, Any]]) -> str:
        return f"{repository}: E   java.lang.OutOfMemoryError: Java heap space"

    def open_pulls(self, token: str, repository: str) -> list[dict[str, Any]]:
        return [self.pull] if self.open else []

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


def watcher(tmp_path: Path, quiet: QuietWindows, command: tuple[str, ...] | None) -> tuple[Inbox, Merges]:
    owner_inbox = inbox(tmp_path)
    owner_inbox.threads.open("101", "Make the HUD clock bigger", False, None)
    owner_inbox.threads.note("101", f"Pull request: <{PULL_REQUEST}>\nDone.")
    config = example()
    assert config.review is not None
    repository = config.repository.model_copy(update={"name": REPOSITORY})
    reviewed = config.review.model_copy(update={"command": command})
    review = None if command is None else Reviews(owner_inbox, reviewed, "token", tmp_path)
    return owner_inbox, Merges(owner_inbox, repository, quiet, "token", Pokes(), review)


def checked(watch: Merges) -> None:
    watch.due = datetime.now(UTC)
    watch.poll()


def test_a_green_pull_request_is_squash_merged_its_branch_deleted_and_its_thread_told(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), APPROVES)
    checked(watch)

    assert (github.merged, github.deleted) == ([7], ["maintainer/2026-11-24T1500"])
    assert MERGED_NOTE.format(url=PULL_REQUEST) in notes(owner_inbox, "101")
    assert list(owner_inbox.digest.day.lines["Merged"].values()) == [f"[#7]({PULL_REQUEST}) a bigger clock"]


def test_a_red_pull_request_goes_back_to_work_once_in_its_thread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github = FakeGithub(monkeypatch, [RED])
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), APPROVES)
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
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), APPROVES)
    checked(watch)

    [request] = owner_inbox.state.pending
    assert (request.thread, request.text.splitlines()[0]) == ("101", "Make the HUD clock bigger")
    assert "failed CI: CI https://github.com/x/runs/1" in request.text
    assert f"{REPOSITORY}: E   java.lang.OutOfMemoryError: Java heap space" in request.text
    assert "fix the tests or the CI setup instead" in request.text


def test_a_quiet_window_holds_the_merge_until_it_ends(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(minutes=10)), APPROVES)
    checked(watch)
    assert github.merged == []
    watch.quiet = held(datetime.now(UTC) - timedelta(minutes=50))
    checked(watch)

    assert github.merged == [7]


def test_every_merge_has_the_drift_check_look_at_the_ops_table(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), APPROVES)
    checked(watch)

    assert isinstance(watch.merged, Pokes) and watch.merged == ["merged"]


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        "deploy/ops/verbs.toml",
        "deploy/maintainer/steward.yaml",
        "src/retrospeedlab/backend/maintainer/router.py",
    ],
)
def test_a_green_pull_request_on_a_reviewed_path_waits_for_the_owner_while_codex_cannot_review(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, path: str
) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    github.files = ["src/retrospeedlab/games/keytooth/hud.py", path]
    owner_inbox, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), CANNOT)
    checked(watch)
    checked(watch)

    note = OWNER_MERGE_NOTE.format(url=PULL_REQUEST, paths=path, reason=UNREVIEWED)
    assert github.merged == [] and notes(owner_inbox, "101").count(note) == 1


def test_a_green_pull_request_on_no_reviewed_path_merges_without_asking_codex(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    github = FakeGithub(monkeypatch, [GREEN])
    _, watch = watcher(tmp_path, held(datetime.now(UTC) - timedelta(hours=2)), CANNOT)
    checked(watch)

    assert github.merged == [7] and github.comments == []
