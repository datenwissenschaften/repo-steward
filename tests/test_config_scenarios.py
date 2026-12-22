import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward.config import Config, QuietWindows, load_config
from tests.conftest import EXAMPLE

scenarios("config.feature")

Loaded = dict[str, object]


@pytest.fixture
def loaded() -> Loaded:
    return {"path": EXAMPLE}


@given("the vault has set the private values")
def private_values_set() -> None:
    return None


@given(parsers.parse("the vault has not set {name}"))
def private_value_missing(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    monkeypatch.delenv(name)


def changed_example(loaded: Loaded, tmp_path: Path, text: str) -> None:
    changed = tmp_path / "steward.yaml"
    changed.write_text(text, encoding="utf-8")
    loaded["path"] = changed


def example_text() -> str:
    return EXAMPLE.read_text(encoding="utf-8")


@given(parsers.parse("the config carries the old key {key}"))
def old_key(loaded: Loaded, tmp_path: Path, key: str) -> None:
    changed_example(loaded, tmp_path, example_text() + f"{key}: ['01:35']\n")


@given("the config names no owner paths")
def no_owner_paths(loaded: Loaded, tmp_path: Path) -> None:
    listed = re.sub(r"  owner_paths:\n(    - .+\n)+", "  owner_paths: []\n", example_text())
    changed_example(loaded, tmp_path, listed)


@given("the quiet window starts at 1:35 without quotes")
def unquoted_start(loaded: Loaded, tmp_path: Path) -> None:
    changed_example(loaded, tmp_path, example_text().replace('["01:35"]', "[1:35]"))


@given(parsers.parse("the digest hour is {hour}"))
def digest_hour(loaded: Loaded, tmp_path: Path, hour: str) -> None:
    changed_example(loaded, tmp_path, example_text().replace("digest_hour: 8", f"digest_hour: {hour}"))


@given(parsers.parse("the owner's time zone is {zone}"))
def unknown_zone(loaded: Loaded, tmp_path: Path, zone: str) -> None:
    changed_example(loaded, tmp_path, example_text().replace("Africa/Johannesburg", zone))


@when("the steward loads examples/retrospeedlab/steward.yaml")
@when("the steward loads the config")
def load(loaded: Loaded) -> None:
    path = loaded["path"]
    assert isinstance(path, Path)
    try:
        loaded["config"] = load_config(path)
    except ValueError as error:
        loaded["error"] = str(error)


def config_of(loaded: Loaded) -> Config:
    found = loaded["config"]
    assert isinstance(found, Config)
    return found


@then(parsers.parse("it maintains {repository}"))
def maintains(loaded: Loaded, repository: str) -> None:
    assert config_of(loaded).repository.name == repository


@then("a pull request that touches deploy/ waits for the owner's merge")
def owner_path(loaded: Loaded) -> None:
    assert "deploy/maintainer/setup.sh".startswith(config_of(loaded).repository.owner_paths)


@then("a pull request that touches deploy/ merges once green")
def no_owner_path(loaded: Loaded) -> None:
    assert config_of(loaded).repository.owner_paths == ()
    assert not "deploy/maintainer/setup.sh".startswith(config_of(loaded).repository.owner_paths)


@then("it reads the owner and their Discord channel from the environment")
def owner_from_environment(loaded: Loaded) -> None:
    assert config_of(loaded).discord.owner == "1100000000000000002"
    assert config_of(loaded).discord.channel == "1100000000000000003"


@then(parsers.parse("it refuses to start, naming {name}"))
def refused(loaded: Loaded, name: str) -> None:
    shown = {"the quoted time": "quoted time"}
    assert "config" not in loaded
    assert shown.get(name, name) in str(loaded["error"])


@given(parsers.parse("a quiet window that starts at {start} for {minutes:d} minutes"), target_fixture="quiet")
def quiet_window(start: str, minutes: int) -> QuietWindows:
    return QuietWindows.model_validate({"starts": [start], "minutes": minutes})


@then(parsers.parse("{moment} is quiet"))
def is_quiet(quiet: QuietWindows, moment: str) -> None:
    assert quiet.blocks(at(moment))


@then(parsers.parse("{moment} is not quiet"))
def is_not_quiet(quiet: QuietWindows, moment: str) -> None:
    assert not quiet.blocks(at(moment))


def at(moment: str) -> datetime:
    hour, minute = moment.split(":")
    return datetime(2026, 11, 18, int(hour), int(minute), tzinfo=UTC)


@then(parsers.parse("the digest goes out at {hour:d} in {zone}"))
def digest_time(loaded: Loaded, hour: int, zone: str) -> None:
    assert config_of(loaded).discord.digest_hour == hour
    assert str(config_of(loaded).discord.time_zone) == zone
