import json
from pathlib import Path

import pytest
import sentry_sdk
from loguru import logger
from sentry_sdk.envelope import Envelope
from sentry_sdk.transport import Transport

from repo_steward.environment import FILTERED, secret_values, setup_logging

SECRET = "upload-key-4f2b9c"


class Recorded(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[str] = []

    def capture_envelope(self, envelope: Envelope) -> None:
        self.events.append(json.dumps(envelope.get_event()))


def leak(settings: str) -> None:
    raise RuntimeError(f"upload failed for {settings}")


def upload(token: str) -> None:
    raise RuntimeError(f"upload failed with a token of {len(token)} characters")


def test_bugsink_events_carry_no_secret_and_no_frame_locals(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("BUGSINK_DSN", "https://public@bugs.invalid/1")
    monkeypatch.setenv("BACKEND_API_KEY", SECRET)
    setup_logging("WARNING", tmp_path / "steward.log")
    recorded = Recorded()
    sentry_sdk.get_client().transport = recorded
    try:
        leak(f"Upload(api_key='{SECRET}')")
    except RuntimeError:
        sentry_sdk.capture_exception()
    sentry_sdk.get_client().close()

    assert len(recorded.events) == 1
    assert SECRET not in recorded.events[0]
    assert FILTERED in recorded.events[0]
    assert '"vars"' not in recorded.events[0]


def test_secret_values_are_the_long_values_of_secret_names() -> None:
    environment = {"BACKEND_API_KEY": SECRET, "GITHUB_TOKEN": "short", "FRONTEND_URL": "https://retrospeedlab.com"}

    assert secret_values(environment) == [SECRET]


def test_a_logged_traceback_shows_no_local_values_and_only_the_steward_reads_the_log(tmp_path: Path) -> None:
    log_file = tmp_path / "logs" / "steward.log"
    log_file.parent.mkdir(mode=0o755)
    setup_logging("INFO", log_file)
    try:
        upload(SECRET)
    except RuntimeError:
        logger.exception("The upload failed")
    logger.remove()

    assert SECRET not in log_file.read_text(encoding="utf-8")
    assert log_file.parent.stat().st_mode & 0o777 == 0o700
