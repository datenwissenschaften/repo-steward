import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from repo_steward import repos
from repo_steward.repos import (
    Repo,
    changed,
    collect,
    discard,
    failing_check,
    listed_checks,
    mirror_git,
    prepare,
    push,
    read_as_agent,
    rules_checks,
    title,
)

BRANCH = "maintainer/run"
RULES = """# AGENTS.md

## Checks

All must pass before a commit:

- `uv run --locked ruff check`
- `uv run --locked pytest -q`
- `gitleaks dir . --redact`

## Python

- `uv run something-else`
"""
IDENTITY = ["-c", "user.name=maintainer", "-c", "user.email=maintainer@example.com"]
# split, so the scan of this repository does not find the token the tests commit
LEAKED = "gh" + "p_Zq7Lm2Xv9Rt4Kp8Wn3Hs6Jd1Fb5Gc0Ya7UeQ"
ALLOWED = "[extend]\nuseDefault = true\n\n[[allowlists]]\npaths = ['''settings\\.py$''']\n"


def run(path: Path, *arguments: str) -> str:
    return subprocess.run(["git", *IDENTITY, *arguments], cwd=path, check=True, capture_output=True, text=True).stdout


def commit(path: Path, name: str) -> None:
    (path / name).write_text(name, encoding="utf-8")
    run(path, "add", name)
    run(path, "commit", "--quiet", "-m", f"fix: {name}")


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Repo:
    monkeypatch.setattr(repos, "AS_AGENT", ())
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "agent.gitconfig"))
    origin = tmp_path / "origin.git"
    run(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(origin))
    seed = tmp_path / "seed"
    run(tmp_path, "clone", "--quiet", str(origin), str(seed))
    commit(seed, "app.py")
    (seed / "AGENTS.md").write_text(RULES, encoding="utf-8")
    run(seed, "add", "AGENTS.md")
    run(seed, "commit", "--quiet", "-m", "docs: rules")
    run(seed, "push", "--quiet", "origin", "HEAD:main")
    mirror = tmp_path / "mirrors" / "work.git"
    run(tmp_path, "clone", "--quiet", "--bare", str(origin), str(mirror))
    work = Repo("owner/work", tmp_path / "agent" / "work", mirror, "AGENTS.md", ("true",))
    prepare(work, BRANCH)
    return work


def test_the_agent_commit_reaches_github_through_the_mirror(repo: Repo) -> None:
    commit(repo.path, "change.py")

    reviewed = run(repo.path, "rev-parse", BRANCH).strip()
    assert changed(repo, BRANCH)
    collect(repo, BRANCH)
    with pytest.raises(RuntimeError):
        push(repo, "token", BRANCH, "0" * 40)
    push(repo, "token", BRANCH, reviewed)

    assert title(repo, BRANCH) == "fix: change.py"
    assert mirror_git(repo, "ls-remote", "origin", BRANCH).split()[0] == reviewed


def test_the_agent_trusts_only_the_mirror_and_the_image_trusts_nothing(repo: Repo, tmp_path: Path) -> None:
    prepare(repo, BRANCH)
    config = tmp_path / "agent.gitconfig"

    assert run(tmp_path, "config", "--file", str(config), "--get-all", "safe.directory").split() == [str(repo.mirror)]
    assert "safe.directory" not in (Path(__file__).parents[1] / "deploy" / "Dockerfile").read_text(encoding="utf-8")


def test_an_untouched_repository_has_no_change(repo: Repo) -> None:
    assert not changed(repo, BRANCH)


def test_a_discarded_run_leaves_main_checked_out(repo: Repo) -> None:
    commit(repo.path, "change.py")
    discard(repo, BRANCH)

    assert not (repo.path / "change.py").exists()
    assert BRANCH not in run(repo.path, "branch", "--list")


def test_a_missing_report_reads_as_none(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repos, "AS_AGENT", ())
    report = tmp_path / "report.md"

    assert read_as_agent(report) is None
    report.write_text("The report", encoding="utf-8")
    assert read_as_agent(report) == "The report"


def test_a_check_that_runs_out_of_time_fails(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repos, "CHECK_LIMIT", ("timeout", "1"))
    assert failing_check(replace(repo, checks=("true", "sleep 5")), {}) == "sleep 5"
    assert failing_check(repo, {}) is None


def test_the_repository_is_checked_with_the_commands_its_rules_list_on_main(repo: Repo) -> None:
    assert rules_checks(repo) == ("uv run --locked ruff check", "uv run --locked pytest -q", "gitleaks dir . --redact")


def test_rules_without_checks_are_refused() -> None:
    with pytest.raises(ValueError, match="no ## Checks"):
        listed_checks("AGENTS.md", "# AGENTS.md\n\n## Python\n\n- `uv run x`\n")


def leak(repo: Repo) -> str:
    (repo.path / "settings.py").write_text(f'GITHUB_TOKEN = "{LEAKED}"\n', encoding="utf-8")
    run(repo.path, "add", "settings.py")
    run(repo.path, "commit", "--quiet", "-m", "feat: settings")
    collect(repo, BRANCH)
    return run(repo.path, "rev-parse", BRANCH).strip()


def test_a_commit_with_a_secret_never_reaches_github(repo: Repo) -> None:
    leaked = leak(repo)

    with pytest.raises(RuntimeError, match="gitleaks"):
        push(repo, "token", BRANCH, leaked)
    assert BRANCH not in mirror_git(repo, "ls-remote", "origin")


def test_the_secret_scan_follows_the_allowlist_on_main(repo: Repo, tmp_path: Path) -> None:
    seed = tmp_path / "seed"
    (seed / ".gitleaks.toml").write_text(ALLOWED, encoding="utf-8")
    run(seed, "add", ".gitleaks.toml")
    run(seed, "commit", "--quiet", "-m", "chore: allowlist")
    run(seed, "push", "--quiet", "origin", "HEAD:main")
    run(repo.mirror, "fetch", "--quiet", "origin", "+refs/heads/main:refs/heads/main")
    leaked = leak(repo)

    push(repo, "token", BRANCH, leaked)

    assert mirror_git(repo, "ls-remote", "origin", BRANCH).split()[0] == leaked


def test_nothing_is_pushed_without_the_secret_scan(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repos, "GITLEAKS", "gitleaks-not-installed")
    commit(repo.path, "change.py")
    collect(repo, BRANCH)

    with pytest.raises(FileNotFoundError):
        push(repo, "token", BRANCH, run(repo.path, "rev-parse", BRANCH).strip())
    assert BRANCH not in mirror_git(repo, "ls-remote", "origin")
