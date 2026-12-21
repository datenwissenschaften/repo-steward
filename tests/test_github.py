from typing import Any

import httpx
import pytest

from repo_steward import github
from repo_steward.github import (
    API_URL,
    CI_PASSED,
    ci_state,
    failure_logs,
    latest_failures,
    own,
    workflow_runs,
)

REPOSITORY = "owner/core"


def run(name: str, status: str, conclusion: str | None, sha: str) -> dict[str, object]:
    return {"name": name, "status": status, "conclusion": conclusion, "head_sha": sha, "html_url": f"https://ci/{sha}"}


def pull(head_repository: str | None, ref: str) -> dict[str, Any]:
    head_repo = None if head_repository is None else {"full_name": head_repository}
    return {"head": {"ref": ref, "repo": head_repo}, "base": {"repo": {"full_name": REPOSITORY}}}


def test_only_the_last_completed_run_of_each_workflow_counts() -> None:
    runs = [
        run("CI", "in_progress", None, "c0ffee0"),
        run("CI", "completed", "failure", "bad1234"),
        run("CI", "completed", "success", "good123"),
        run("CodeQL", "completed", "success", "bad1234"),
        run("CodeQL", "completed", "failure", "old4567"),
    ]

    assert latest_failures(runs) == [run("CI", "completed", "failure", "bad1234")]


def test_a_green_main_lists_nothing() -> None:
    assert latest_failures([run("CI", "completed", "success", "good123")]) == []


def test_a_maintainer_branch_of_the_same_repository_is_its_own() -> None:
    assert own(pull(REPOSITORY, "maintainer/2026-11-16T0900"), "maintainer/")


def test_a_pull_request_from_a_fork_is_never_its_own() -> None:
    assert not own(pull("attacker/core", "maintainer/2026-11-16T0900"), "maintainer/")


def test_a_pull_request_from_a_deleted_fork_is_never_its_own() -> None:
    assert not own(pull(None, "maintainer/2026-11-16T0900"), "maintainer/")


def test_a_branch_outside_the_maintainer_prefix_is_not_its_own() -> None:
    assert not own(pull(REPOSITORY, "feature/search"), "maintainer/")


def test_ci_passes_only_when_every_check_run_finished_green() -> None:
    assert ci_state([{"conclusion": "success"}, {"conclusion": "skipped"}]) == CI_PASSED
    assert ci_state([{"conclusion": "success"}, {"conclusion": None}]) != CI_PASSED
    assert ci_state([{"conclusion": "failure"}]) != CI_PASSED
    assert ci_state([]) != CI_PASSED


def test_a_commit_passes_ci_when_its_actions_runs_passed(monkeypatch: pytest.MonkeyPatch) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/repos/{REPOSITORY}/actions/runs"
        assert request.url.params["head_sha"] == "c0ffee0"
        return httpx.Response(200, json={"workflow_runs": [{"conclusion": "success"}, {"conclusion": "skipped"}]})

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)
    assert ci_state(workflow_runs("token", REPOSITORY, "c0ffee0")) == CI_PASSED


JOB_LOG = """2026-11-26T07:58:01.0000000Z ##[group]Run actions/checkout@v4
2026-11-26T07:58:02.0000000Z Checked out.
2026-11-26T07:58:03.0000000Z ##[group]Run uv run pytest -q
2026-11-26T07:58:04.0000000Z ....F
2026-11-26T07:58:05.0000000Z =================================== FAILURES ===================================
2026-11-26T07:58:06.0000000Z ___________________________ test_gold_job ___________________________
2026-11-26T07:58:07.0000000Z E   java.lang.OutOfMemoryError: Java heap space
2026-11-26T07:58:08.0000000Z FAILED tests/test_gold.py::test_gold_job - OutOfMemoryError
2026-11-26T07:58:09.0000000Z ##[error]Process completed with exit code 1.
2026-11-26T07:58:10.0000000Z ##[group]Run Post job cleanup.
2026-11-26T07:58:11.0000000Z Cleaned up.
"""


def test_a_red_run_shows_the_failures_of_its_failed_step_only_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_value_123")

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/repos/{REPOSITORY}/actions/runs/9/jobs":
            jobs = [
                {"id": 1, "name": "lint", "conclusion": "success"},
                {"id": 2, "name": "test", "conclusion": "failure"},
            ]
            return httpx.Response(200, json={"jobs": jobs})
        if request.url.path == f"/repos/{REPOSITORY}/actions/jobs/2/logs":
            return httpx.Response(302, headers={"Location": "https://logs.example/2.txt"})
        assert "Authorization" not in request.headers
        return httpx.Response(200, text=JOB_LOG.replace("Java heap space", "Java heap space ghp_secret_value_123"))

    def client(token: str) -> httpx.Client:
        headers = {"Authorization": f"Bearer {token}"}
        return httpx.Client(base_url=API_URL, headers=headers, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)
    runs = [{"id": 9, "name": "CI", "conclusion": "failure"}, {"id": 8, "name": "CodeQL", "conclusion": "success"}]
    shown = failure_logs("token", REPOSITORY, runs)

    assert shown.startswith("CI / test:\n```\n=================================== FAILURES")
    assert "Java heap space [Filtered]" in shown and "FAILED tests/test_gold.py::test_gold_job" in shown
    assert "##[error]Process completed with exit code 1." in shown
    assert "Checked out" not in shown and "Post job cleanup" not in shown and "2026-11-26T" not in shown


@pytest.mark.parametrize(
    ("statuses", "expected_error"),
    [([502, 200], None), ([502, 502], 502), ([401], 401)],
)
def test_main_ci_retries_a_gateway_error_once(
    monkeypatch: pytest.MonkeyPatch, statuses: list[int], expected_error: int | None
) -> None:
    remaining = statuses.copy()

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == f"/repos/{REPOSITORY}/actions/runs"
        assert dict(request.url.params) == {"branch": "main", "event": "push", "per_page": "30"}
        status = remaining.pop(0)
        payload = {"workflow_runs": [run("CI", "completed", "success", "good123")]}
        return httpx.Response(status, json=payload)

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)
    if expected_error is None:
        assert github.red_checks("token", REPOSITORY) == []
    else:
        with pytest.raises(httpx.HTTPStatusError) as error:
            github.red_checks("token", REPOSITORY)
        assert error.value.response.status_code == expected_error
    assert remaining == []


def test_the_files_of_a_pull_request_are_read_page_by_page_with_renamed_sources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pages = {
        "1": [{"filename": f"src/file{index}.py"} for index in range(github.PAGE_SIZE)],
        "2": [{"filename": "docs/new.md", "previous_filename": "deploy/old.md"}],
    }

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/repos/{REPOSITORY}/pulls/7/files"
        return httpx.Response(200, json=pages[request.url.params["page"]])

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)
    files = github.pull_files("token", REPOSITORY, 7)

    assert len(files) == github.PAGE_SIZE + 2
    assert files[-2:] == ["docs/new.md", "deploy/old.md"]


def test_a_merged_pull_request_is_read_from_github_once(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json={"title": "Fix", "merged": True, "merged_at": "2026-12-01T10:00:00Z"})

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)
    for _ in range(2):
        assert github.pull_state("token", REPOSITORY, "41") == ("Fix", github.PULL_MERGED, "2026-12-01T10:00:00Z")
        github.open_states.clear()

    assert asked == [f"/repos/{REPOSITORY}/pulls/41"]


@pytest.mark.parametrize("status", [httpx.codes.NOT_FOUND, httpx.codes.GONE])
def test_a_pull_request_whose_repository_is_gone_counts_as_closed(
    monkeypatch: pytest.MonkeyPatch, status: httpx.codes
) -> None:
    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(lambda _: httpx.Response(status)))

    monkeypatch.setattr(github, "client", client)

    assert github.read_pull_state("token", REPOSITORY, "18") == (github.PULL_GONE, github.PULL_CLOSED, None)


def test_any_other_error_reading_a_pull_request_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def client(token: str) -> httpx.Client:
        respond = httpx.MockTransport(lambda _: httpx.Response(httpx.codes.INTERNAL_SERVER_ERROR))
        return httpx.Client(base_url=API_URL, transport=respond)

    monkeypatch.setattr(github, "client", client)

    with pytest.raises(httpx.HTTPStatusError):
        github.read_pull_state("token", REPOSITORY, "18")


def test_open_pull_requests_are_every_branch_of_the_repository_but_never_a_fork(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    listed = [
        {**pull(REPOSITORY, "maintainer/2026-12-21T1200"), "number": 1},
        {**pull(REPOSITORY, "fix/search-silence"), "number": 2},
        {**pull("attacker/core", "fix/search-silence"), "number": 3},
        {**pull(None, "fix/gone"), "number": 4},
    ]

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(lambda _: httpx.Response(200, json=listed)))

    monkeypatch.setattr(github, "client", client)

    assert [found["number"] for found in github.open_pulls("token", REPOSITORY)] == [1, 2]
    assert [found["number"] for found in github.own_pulls("token", REPOSITORY, "maintainer/")] == [1]


@pytest.mark.parametrize("answer", [True, False, None])
def test_a_pull_request_reads_as_mergeable_conflicting_or_not_known_yet(
    monkeypatch: pytest.MonkeyPatch, answer: bool | None
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/repos/{REPOSITORY}/pulls/7"
        return httpx.Response(200, json={"number": 7, "mergeable": answer})

    def client(token: str) -> httpx.Client:
        return httpx.Client(base_url=API_URL, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(github, "client", client)

    assert github.mergeable("token", REPOSITORY, 7) is answer
