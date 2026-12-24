import os
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

from loguru import logger

from repo_steward.github import MAIN, clone_url, git_auth

AS_AGENT = ("sudo", "--non-interactive", "--user=agent", "--")
ORIGIN_MAIN = f"origin/{MAIN}"
ROOT = Path("/")
FAILURE_TAIL = 4000
CHECK_LIMIT = ("timeout", "--kill-after=60", "60m")
TIMED_OUT = 124
STOP_LEFTOVERS = ("sh", "-c", "kill -KILL -1 2>/dev/null || true")
CHECKS_SECTION = re.compile(r"^## Checks\n(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
COMMAND = re.compile(r"`([^`]+)`")
GITLEAKS = "gitleaks"
GITLEAKS_CONFIG = ".gitleaks.toml"


@dataclass(slots=True, frozen=True)
class Repo:
    repository: str
    path: Path
    mirror: Path
    rules: str
    checks: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.repository.split("/")[-1]


def listed_checks(rules: str, text: str) -> tuple[str, ...]:
    section = CHECKS_SECTION.search(text)
    if section is None:
        raise ValueError(f"{rules} has no ## Checks section")
    return tuple(COMMAND.findall(section.group(1)))


def rules_checks(repo: Repo) -> tuple[str, ...]:
    return listed_checks(repo.rules, mirror_git(repo, "show", f"{MAIN}:{repo.rules}"))


def as_agent(environment: dict[str, str], cwd: Path, *command: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run([*AS_AGENT, *command], cwd=cwd, capture_output=True, env={**os.environ, **environment})


def agent_run(cwd: Path, *command: str) -> bytes:
    result = as_agent({}, cwd, *command)
    if result.returncode != 0:
        raise RuntimeError(f"{shlex.join(command)} failed as the agent: {result.stderr.decode(errors='replace')}")
    return result.stdout


def agent_git(repo: Repo, *arguments: str) -> str:
    return agent_run(ROOT, "git", "-C", str(repo.path), *arguments).decode()


def mirror_git(repo: Repo, *arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo.mirror), *arguments], check=True, capture_output=True, text=True
    ).stdout


def github_git(token: str, *arguments: str) -> None:
    subprocess.run(["git", *arguments], check=True, env={**os.environ, **git_auth(token)})


def sync(repo: Repo, token: str) -> None:
    if not repo.mirror.is_dir():
        github_git(token, "clone", "--quiet", "--bare", clone_url(repo.repository), str(repo.mirror))
    github_git(token, "-C", str(repo.mirror), "fetch", "--quiet", "origin", f"+refs/heads/{MAIN}:refs/heads/{MAIN}")


# git refuses a repository another user owns; the agent trusts only the mirror, in its own config, so no
# repository the agent writes is ever trusted by the steward's user
def trust_mirror(repo: Repo) -> None:
    mirror = str(repo.mirror)
    agent_run(ROOT, "git", "config", "--global", "--replace-all", "--fixed-value", "safe.directory", mirror, mirror)


def prepare(repo: Repo, branch: str) -> None:
    trust_mirror(repo)
    if not (repo.path / ".git").is_dir():
        agent_run(ROOT, "git", "clone", "--quiet", "--no-local", str(repo.mirror), str(repo.path))
    agent_git(repo, "remote", "set-url", "origin", str(repo.mirror))
    agent_git(repo, "fetch", "--quiet", "--prune", "origin")
    agent_git(repo, "checkout", "--force", "-B", branch, ORIGIN_MAIN)
    agent_git(repo, "clean", "-fd")


def changed(repo: Repo, branch: str) -> bool:
    return int(agent_git(repo, "rev-list", "--count", f"{ORIGIN_MAIN}..{branch}")) > 0


def collect(repo: Repo, branch: str) -> None:
    bundle = repo.mirror.with_suffix(".bundle")
    bundle.write_bytes(agent_run(ROOT, "git", "-C", str(repo.path), "bundle", "create", "-", branch, f"^{ORIGIN_MAIN}"))
    mirror_git(repo, "fetch", "--quiet", str(bundle), f"+refs/heads/{branch}:refs/heads/{branch}")


def title(repo: Repo, branch: str) -> str:
    return mirror_git(repo, "log", "-1", "--format=%s", branch).strip()


# main's config, so a commit can never allowlist its own secret
def scan_secrets(repo: Repo, commit: str) -> None:
    config: dict[str, str] = {}
    if mirror_git(repo, "ls-tree", "--name-only", MAIN, GITLEAKS_CONFIG):
        config["GITLEAKS_CONFIG_TOML"] = mirror_git(repo, "show", f"{MAIN}:{GITLEAKS_CONFIG}")
    result = subprocess.run(
        [GITLEAKS, "git", "--redact", "--no-banner", f"--log-opts={commit} --not {MAIN}", str(repo.mirror)],
        capture_output=True,
        text=True,
        env={**os.environ, **config},
    )
    if result.returncode != 0:
        raise RuntimeError(f"{repo.name}: gitleaks refused {commit}\n{result.stdout}{result.stderr}")


def push(repo: Repo, token: str, branch: str, commit: str) -> None:
    if mirror_git(repo, "rev-parse", branch).strip() != commit:
        raise RuntimeError(f"{repo.name}: {branch} is not the checked commit {commit}")
    scan_secrets(repo, commit)
    github_git(token, "-C", str(repo.mirror), "push", "--quiet", "origin", f"{commit}:refs/heads/{branch}")


def discard(repo: Repo, branch: str) -> None:
    agent_git(repo, "checkout", "--force", "--detach", ORIGIN_MAIN)
    agent_git(repo, "clean", "-fd")
    agent_git(repo, "branch", "-D", branch)


def read_as_agent(path: Path) -> str | None:
    result = as_agent({}, ROOT, "cat", "--", str(path))
    return result.stdout.decode() if result.returncode == 0 else None


def failing_check(repo: Repo, environment: dict[str, str]) -> str | None:
    for check in repo.checks:
        result = as_agent(environment, repo.path, *CHECK_LIMIT, *shlex.split(check))
        if result.returncode == TIMED_OUT:
            logger.warning(f"{repo.name}: {check} ran out of its {CHECK_LIMIT[-1]}")
            return check
        if result.returncode != 0:
            output = (result.stdout + result.stderr).decode(errors="replace")
            logger.warning(f"{repo.name}: {check} failed\n{output[-FAILURE_TAIL:]}")
            return check
        logger.info(f"{repo.name}: {check} passed")
    return None
