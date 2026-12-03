from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from repo_steward.console.producers import ACTIONS_FILE, CARDS_FILE, Producers
from repo_steward.console.push import SUBSCRIPTIONS_FILE, Pusher
from repo_steward.issues import load_board, load_relayed
from repo_steward.state import load_state, saved

TRUNCATED = '{"after": "1", "pending": [{"source": "own'


@pytest.mark.parametrize(
    ("name", "load"),
    [
        ("inbox.json", load_state),
        ("issues.json", load_board),
        ("relayed.json", load_relayed),
        (CARDS_FILE, lambda path: Producers(path.parent)),
        (ACTIONS_FILE, lambda path: Producers(path.parent)),
        (SUBSCRIPTIONS_FILE, lambda path: Pusher(path.parent, "key", "https://steward.example.com")),
    ],
)
def test_a_truncated_state_file_raises_and_stays(tmp_path: Path, name: str, load: Callable[[Path], Any]) -> None:
    path = tmp_path / name
    path.write_text(TRUNCATED, encoding="utf-8")

    with pytest.raises(ValueError):
        load(path)
    assert path.read_text(encoding="utf-8") == TRUNCATED


def test_a_state_file_is_replaced_whole_or_not_at_all(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    saved(path, '{"kept": 1}')

    def interrupted(source: object, target: object) -> None:
        raise OSError("the disk is full")

    monkeypatch.setattr("repo_steward.state.os.replace", interrupted)
    with pytest.raises(OSError):
        saved(path, '{"kept": 2}')

    assert path.read_text(encoding="utf-8") == '{"kept": 1}'
    assert [found.name for found in tmp_path.iterdir()] == ["state.json"]


def test_a_readable_state_file_stays(tmp_path: Path) -> None:
    path = tmp_path / "relayed.json"
    path.write_text('{"a1b2": 3}', encoding="utf-8")
    assert load_relayed(path) == {"a1b2": 3}
    assert path.exists()
