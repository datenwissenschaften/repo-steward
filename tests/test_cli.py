from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from repo_steward.cli import still_open
from repo_steward.sessions import Sessions
from repo_steward.state import Stop, stamp
from tests.test_inbox import asked, inbox


def test_the_digest_lists_the_waiting_requests_open_alerts_plans_and_pauses(tmp_path: Path) -> None:
    owner_inbox = inbox(tmp_path)
    asked(owner_inbox, "Find a faster route\nThe search is stuck")
    owner_inbox.threads.open("a1", "RETRO-SPEEDLAB-OPS-3 · error · Disk almost full\n91%", True, None)
    work = owner_inbox.state.plans
    work.plan, work.step, work.stopped = (
        "suite",
        "2. Website on Reflex\nport web/site",
        [Stop("music-ab", "x", stamp())],
    )
    sessions = Sessions(owner_inbox, lambda request: None, lambda: False)
    sessions.paused_until = datetime(2099, 1, 1, 10, tzinfo=UTC)

    assert still_open(owner_inbox, sessions, None, ZoneInfo("Africa/Johannesburg")) == [
        "⏳ Find a faster route",
        "🚨 RETRO-SPEEDLAB-OPS-3 · error · Disk almost full",
        "📋 suite: 2. Website on Reflex",
        "⏸️ music-ab is paused: a step failed twice",
        "⏸️ Sessions wait for the usage limit until 12:00",
    ]
