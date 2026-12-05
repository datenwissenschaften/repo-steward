from datetime import UTC, datetime, timedelta

from claude_agent_sdk import ResultMessage

from repo_steward.limits import (
    RESET_MARGIN,
    UNKNOWN_RESET_PAUSE,
    limited,
    pause_until,
    reset,
)

NOW = datetime(2026, 11, 23, 12, 5, tzinfo=UTC)


def result(text: str, is_error: bool, status: int | None) -> ResultMessage:
    return ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id="s",
        result=text,
        api_error_status=status,
    )


def test_usage_and_rate_limits_are_recognised() -> None:
    assert limited(result("You've hit your weekly limit · resets 3am (UTC)", True, None))
    assert limited(result("5-hour limit reached ∙ resets 2pm", True, None))
    assert limited(result("Claude AI usage limit reached|1795496400", True, None))
    assert limited(result("API Error: overloaded", True, 429))
    assert not limited(result("API Error: 500 Internal server error", True, 500))
    assert not limited(result("I fixed the weekly limit check.", False, None))


def test_the_reset_time_is_read_from_the_limit_text() -> None:
    assert reset("You've hit your weekly limit · resets 3am (UTC)", NOW) == datetime(2026, 11, 24, 3, tzinfo=UTC)
    assert reset("resets Nov 24, 3am (UTC)", NOW) == datetime(2026, 11, 24, 3, tzinfo=UTC)
    assert reset("resets 2:30pm (UTC)", NOW) == datetime(2026, 11, 23, 14, 30, tzinfo=UTC)
    assert reset("resets 5pm (Africa/Johannesburg)", NOW) == datetime(2026, 11, 23, 15, tzinfo=UTC)
    assert reset("usage limit reached|1795496400", NOW) == datetime.fromtimestamp(1795496400, UTC)
    assert reset("resets 3am (Mars/Olympus)", NOW) is None


def test_sessions_pause_until_the_reset_or_for_a_fixed_time() -> None:
    weekly = result("You've hit your weekly limit · resets 3am (UTC)", True, None)

    assert pause_until(weekly, NOW) == datetime(2026, 11, 24, 3, tzinfo=UTC) + RESET_MARGIN
    assert pause_until(result("Rate limited", True, 429), NOW) == NOW + UNKNOWN_RESET_PAUSE
    assert timedelta(hours=1) == UNKNOWN_RESET_PAUSE
