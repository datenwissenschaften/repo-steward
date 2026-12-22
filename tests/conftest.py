from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

import pytest

from repo_steward import issues
from repo_steward.config import Config, load_config

EXAMPLE = Path(__file__).parents[1] / "examples" / "retrospeedlab" / "steward.yaml"
TABLE = Path(__file__).with_name("fixtures") / "verbs.toml"
PRIVATE = {
    "DISCORD_OWNER_ID": "1100000000000000002",
    "DISCORD_STEWARD_CHANNEL": "1100000000000000003",
    "BUGSINK_API_BASE": "https://bugs.example.com/api/canonical/0",
    "BUGSINK_TEAM_ID": "team",
}


@pytest.fixture(autouse=True)
def private_values(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in PRIVATE.items():
        monkeypatch.setenv(name, value)


def example() -> Config:
    return load_config(EXAMPLE)


@pytest.fixture
def config() -> Config:
    return example()


@pytest.fixture(autouse=True)
def every_poll_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(issues, "CHECK_EVERY", timedelta(0))


# the steward's loop in a test runs a call at once
def run_now(work: Callable[[], None]) -> None:
    work()
