import base64
import itertools
import re
from http import HTTPStatus
from typing import Any

import httpx
from cachetools import LRUCache, TTLCache
from tenacity import retry, retry_if_exception, stop_after_attempt

from repo_steward.environment import redacted

API_URL = "https://api.github.com"
TIMEOUT_SECONDS = 60.0
MAIN = "main"
PULL_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
RUNS_READ = 30
MAIN_RUNS_ATTEMPTS = 2
PAGE_SIZE = 100
UNREADABLE = (httpx.codes.FORBIDDEN, httpx.codes.NOT_FOUND)
NOT_MERGEABLE = (httpx.codes.METHOD_NOT_ALLOWED, httpx.codes.CONFLICT)
PASSED = frozenset({"success", "skipped"})
CI_RUNNING = "CI running"
CI_PASSED = "CI passed"
CI_FAILED = "CI failed"
PULL_MERGED = "merged"
PULL_CLOSED = "closed"
PULL_GONE = "no longer on GitHub"
PULL_MISSING = (httpx.codes.NOT_FOUND, httpx.codes.GONE)
PULL_SECONDS = 300
PULLS_KEPT = 256
FINISHED_KEPT = 4096
MISSING = (httpx.codes.NOT_FOUND,)
RAW = "application/vnd.github.raw+json"
DIFF = "application/vnd.github.diff"
LOG_STAMP = re.compile(r"^\S+Z ")
STEP_START = "##[group]Run "
STEP_ERROR = "##[error]"
FAILURES_HEADING = re.compile(r"^=+ FAILURES =+$")
LOG_HALF = 3000
LOG_GAP = "\n[... the middle of the log is left out ...]\n"
LOG_UNREADABLE = (*UNREADABLE, httpx.codes.GONE)


def clone_url(repository: str) -> str:
    return f"https://github.com/{repository}.git"


def git_auth(token: str) -> dict[str, str]:
    credentials = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    return {
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": f"Authorization: Basic {credentials}",
    }


def client(token: str) -> httpx.Client:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return httpx.Client(base_url=API_URL, headers=headers, timeout=TIMEOUT_SECONDS)


def open_pull_request(token: str, repository: str, branch: str, title: str, body: str) -> dict[str, Any]:
    pull = {"title": title, "head": branch, "base": MAIN, "body": body}
    with client(token) as github:
        response = github.post(f"/repos/{repository}/pulls", json=pull)
        response.raise_for_status()
    found: dict[str, Any] = response.json()
    return found


# a fork's branch is someone else's code, so the gate never merges it
def same_repository(pull: dict[str, Any]) -> bool:
    head = pull["head"]["repo"]
    return head is not None and bool(head["full_name"] == pull["base"]["repo"]["full_name"])


def own(pull: dict[str, Any], prefix: str) -> bool:
    return same_repository(pull) and bool(pull["head"]["ref"].startswith(prefix))


def open_pulls(token: str, repository: str) -> list[dict[str, Any]]:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/pulls", params={"state": "open", "per_page": PAGE_SIZE})
        response.raise_for_status()
    return [pull for pull in response.json() if same_repository(pull)]


def own_pulls(token: str, repository: str, prefix: str) -> list[dict[str, Any]]:
    return [pull for pull in open_pulls(token, repository) if own(pull, prefix)]


# None while GitHub still computes it; a conflicting pull request gets no pull_request CI runs at all
def mergeable(token: str, repository: str, number: int) -> bool | None:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/pulls/{number}")
        response.raise_for_status()
    found: bool | None = response.json()["mergeable"]
    return found


def workflow_runs(token: str, repository: str, sha: str) -> list[dict[str, Any]]:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/actions/runs", params={"head_sha": sha, "per_page": PAGE_SIZE})
        response.raise_for_status()
    runs: list[dict[str, Any]] = response.json()["workflow_runs"]
    return runs


def ci_state(runs: list[dict[str, Any]]) -> str:
    if not runs or any(run["conclusion"] is None for run in runs):
        return CI_RUNNING
    return CI_PASSED if all(run["conclusion"] in PASSED for run in runs) else CI_FAILED


PullState = tuple[str, str, str | None]
open_states: TTLCache[tuple[str, str], PullState] = TTLCache(maxsize=PULLS_KEPT, ttl=PULL_SECONDS)
finished_states: LRUCache[tuple[str, str], PullState] = LRUCache(maxsize=FINISHED_KEPT)


# a merged or closed pull request never changes again, so its state is kept for good
def pull_state(token: str, repository: str, number: str) -> PullState:
    key = (repository, number)
    if (found := finished_states.get(key)) is not None:
        return found
    if (found := open_states.get(key)) is not None:
        return found
    found = read_pull_state(token, repository, number)
    kept = finished_states if found[1] in (PULL_MERGED, PULL_CLOSED) else open_states
    kept[key] = found
    return found


def read_pull_state(token: str, repository: str, number: str) -> PullState:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/pulls/{number}")
    # a deleted repository or pull request will never change again, so it reads as closed
    if response.status_code in PULL_MISSING:
        return PULL_GONE, PULL_CLOSED, None
    response.raise_for_status()
    pull = response.json()
    if pull["merged"]:
        return pull["title"], PULL_MERGED, pull["merged_at"]
    if pull["state"] == "closed":
        return pull["title"], PULL_CLOSED, None
    return pull["title"], ci_state(workflow_runs(token, repository, pull["head"]["sha"])), None


def merge(token: str, repository: str, pull: dict[str, Any]) -> str | None:
    body = {
        "sha": pull["head"]["sha"],
        "merge_method": "squash",
        "commit_title": pull["title"],
        "commit_message": pull["body"],
    }
    with client(token) as github:
        response = github.put(f"/repos/{repository}/pulls/{pull['number']}/merge", json=body)
    if response.status_code in NOT_MERGEABLE:
        return None
    response.raise_for_status()
    return str(response.json()["sha"])


def file_at(token: str, repository: str, path: str, ref: str) -> str | None:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/contents/{path}", params={"ref": ref}, headers={"Accept": RAW})
    if response.status_code in MISSING:
        return None
    response.raise_for_status()
    return str(response.text)


def head_commit(token: str, repository: str) -> str:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/commits/{MAIN}")
        response.raise_for_status()
    return str(response.json()["sha"])


def path_commits(token: str, repository: str, path: str) -> list[str]:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/commits", params={"path": path, "per_page": RUNS_READ})
        response.raise_for_status()
    return [commit["sha"] for commit in response.json()]


def changed_paths(changed: dict[str, str]) -> list[str]:
    return (
        [changed["filename"], changed["previous_filename"]] if "previous_filename" in changed else [changed["filename"]]
    )


def pull_files(token: str, repository: str, number: int) -> list[str]:
    files: list[str] = []
    with client(token) as github:
        for page in itertools.count(1):
            query = {"per_page": PAGE_SIZE, "page": page}
            response = github.get(f"/repos/{repository}/pulls/{number}/files", params=query)
            response.raise_for_status()
            files += [path for changed in response.json() for path in changed_paths(changed)]
            if len(response.json()) < PAGE_SIZE:
                break
    return files


def pull_diff(token: str, repository: str, number: int) -> str:
    with client(token) as github:
        response = github.get(f"/repos/{repository}/pulls/{number}", headers={"Accept": DIFF})
        response.raise_for_status()
    return response.text


def comment(token: str, repository: str, number: int, body: str) -> None:
    with client(token) as github:
        github.post(f"/repos/{repository}/issues/{number}/comments", json={"body": body}).raise_for_status()


def close_pull(token: str, repository: str, number: int) -> None:
    with client(token) as github:
        github.patch(f"/repos/{repository}/pulls/{number}", json={"state": "closed"}).raise_for_status()


def delete_branch(token: str, repository: str, branch: str) -> None:
    with client(token) as github:
        github.delete(f"/repos/{repository}/git/refs/heads/{branch}").raise_for_status()


def instructions(token: str, repository: str, owner: str, label: str) -> list[dict[str, str | None]]:
    query = {"state": "open", "labels": label, "creator": owner}
    with client(token) as github:
        response = github.get(f"/repos/{repository}/issues", params=query)
        response.raise_for_status()
    issues = [issue for issue in response.json() if "pull_request" not in issue and issue["user"]["login"] == owner]
    return [
        {"issue": f"{repository}#{issue['number']}", "title": issue["title"], "body": issue["body"]} for issue in issues
    ]


def failed_step(log: str) -> str:
    lines = [LOG_STAMP.sub("", line, count=1) for line in log.splitlines()]
    end = next((index for index, line in enumerate(lines) if line.startswith(STEP_ERROR)), len(lines) - 1)
    starts = [index for index, line in enumerate(lines[:end]) if line.startswith(STEP_START)]
    step = lines[starts[-1] if starts else 0 : end + 1]
    failures = next((index for index, line in enumerate(step) if FAILURES_HEADING.match(line)), 0)
    shown = "\n".join(step[failures:])
    return shown if len(shown) <= 2 * LOG_HALF else shown[:LOG_HALF] + LOG_GAP + shown[-LOG_HALF:]


def failed_jobs(github: httpx.Client, repository: str, run: dict[str, Any]) -> str:
    response = github.get(f"/repos/{repository}/actions/runs/{run['id']}/jobs", params={"filter": "latest"})
    response.raise_for_status()
    shown: list[str] = []
    for job in (job for job in response.json()["jobs"] if job["conclusion"] == "failure"):
        log = github.get(f"/repos/{repository}/actions/jobs/{job['id']}/logs", follow_redirects=True)
        text = (
            f"HTTP {log.status_code}" if log.status_code in LOG_UNREADABLE else failed_step(log.raise_for_status().text)
        )
        shown.append(f"{run['name']} / {job['name']}:\n```\n{redacted(text)}\n```")
    return "\n\n".join(shown)


def failure_logs(token: str, repository: str, runs: list[dict[str, Any]]) -> str:
    with client(token) as github:
        return "\n\n".join(failed_jobs(github, repository, run) for run in runs if run["conclusion"] == "failure")


def latest_failures(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for run in runs:
        if run["status"] == "completed":
            latest.setdefault(run["name"], run)
    return [run for run in latest.values() if run["conclusion"] == "failure"]


def bad_gateway(error: BaseException) -> bool:
    return isinstance(error, httpx.HTTPStatusError) and error.response.status_code == HTTPStatus.BAD_GATEWAY


@retry(retry=retry_if_exception(bad_gateway), stop=stop_after_attempt(MAIN_RUNS_ATTEMPTS), reraise=True)
def main_runs(github: httpx.Client, repository: str) -> httpx.Response:
    query: dict[str, str | int] = {"branch": MAIN, "event": "push", "per_page": RUNS_READ}
    response = github.get(f"/repos/{repository}/actions/runs", params=query)
    if response.status_code not in UNREADABLE:
        response.raise_for_status()
    return response


def red_checks(token: str, repository: str) -> list[dict[str, str]]:
    with client(token) as github:
        response = main_runs(github, repository)
        if response.status_code in UNREADABLE:
            return [{"repository": repository, "unreadable": f"HTTP {response.status_code}"}]
        return [
            {
                "repository": repository,
                "workflow": run["name"],
                "commit": run["head_sha"][:7],
                "url": run["html_url"],
                "log": failed_jobs(github, repository, run),
            }
            for run in latest_failures(response.json()["workflow_runs"])
        ]
