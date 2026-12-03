import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from claude_agent_sdk import ResultMessage

RATE_LIMITED = 429
LIMIT_TEXT = re.compile(
    r"\b(weekly|session|usage|daily|5-hour|hourly)\s+limit\b|limit reached|rate.?limit", re.IGNORECASE
)
RESET_TEXT = re.compile(
    r"resets\s+(?:(?P<month>[A-Za-z]{3})\s+(?P<day>\d{1,2}),?\s+)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)(?:\s*\((?P<zone>[^)]+)\))?",
    re.IGNORECASE,
)
RESET_EPOCH = re.compile(r"\|(\d{10})\b")
RESET_MARGIN = timedelta(minutes=5)
UNKNOWN_RESET_PAUSE = timedelta(hours=1)
HALF_DAY_HOURS = 12
CLAUDE = "Claude"
CODEX = "Codex"
CODEX_LIMIT = re.compile(r"hit your usage limit", re.IGNORECASE)
CODEX_RESET = re.compile(r"try again at (?P<when>[^\n]+?)\.?\s*$", re.IGNORECASE | re.MULTILINE)
ORDINAL = re.compile(r"(?<=\d)(st|nd|rd|th)\b")
CODEX_DATE = "%b %d, %Y %I:%M %p"
CODEX_TIME = "%I:%M %p"


class UsageLimit(Exception):
    def __init__(self, provider: str, until: datetime) -> None:
        super().__init__(f"{provider} usage limit until {until:%Y-%m-%d %H:%M} UTC")
        self.until = until


def result_text(message: ResultMessage) -> str:
    return " ".join(part for part in (message.result, *(message.errors or ())) if part)


def limited(message: ResultMessage) -> bool:
    return message.is_error and (
        message.api_error_status == RATE_LIMITED or bool(LIMIT_TEXT.search(result_text(message)))
    )


def reset(text: str, now: datetime) -> datetime | None:
    if epoch := RESET_EPOCH.search(text):
        return datetime.fromtimestamp(int(epoch[1]), UTC)
    if (found := RESET_TEXT.search(text)) is None:
        return None
    try:
        zone = ZoneInfo(found["zone"]) if found["zone"] else UTC
    except ZoneInfoNotFoundError:
        return None
    local = now.astimezone(zone)
    hour = int(found["hour"]) % HALF_DAY_HOURS + (HALF_DAY_HOURS if found["half"].lower() == "pm" else 0)
    moment = local.replace(hour=hour, minute=int(found["minute"] or 0), second=0, microsecond=0)
    if found["month"]:
        moment = moment.replace(month=datetime.strptime(found["month"].title(), "%b").month, day=int(found["day"]))
        return (moment if moment > local else moment.replace(year=moment.year + 1)).astimezone(UTC)
    return (moment if moment > local else moment + timedelta(days=1)).astimezone(UTC)


def paused(until: datetime | None, now: datetime) -> datetime:
    return now + UNKNOWN_RESET_PAUSE if until is None else until + RESET_MARGIN


def pause_until(message: ResultMessage, now: datetime) -> datetime:
    return paused(reset(result_text(message), now), now)


def codex_reset(text: str, now: datetime) -> datetime | None:
    if (found := CODEX_RESET.search(text)) is None:
        return None
    when = ORDINAL.sub("", found["when"]).strip()
    for shape in (CODEX_DATE, CODEX_TIME):
        try:
            parsed = datetime.strptime(when, shape)
        except ValueError:
            continue
        if shape == CODEX_DATE:
            return parsed.replace(tzinfo=UTC)
        moment = now.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0)
        return moment if moment > now else moment + timedelta(days=1)
    return None


def codex_limit(text: str, now: datetime) -> UsageLimit | None:
    return UsageLimit(CODEX, paused(codex_reset(text, now), now)) if CODEX_LIMIT.search(text) else None
