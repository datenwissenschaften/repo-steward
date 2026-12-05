from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
WEEK = timedelta(days=7)


# how long ago, the way a chat says it; older times in the owner's own time zone
def ago(at: datetime, now: datetime, zone: ZoneInfo) -> str:
    since = now - at
    if since < MINUTE:
        return "just now"
    if since < HOUR:
        return f"{since // MINUTE} min ago"
    if since < DAY:
        return f"{since // HOUR} h ago"
    local, today = at.astimezone(zone), now.astimezone(zone).date()
    if local.date() == today - DAY:
        return f"yesterday {local:%H:%M}"
    if since < WEEK:
        return f"{local:%a %H:%M}"
    return f"{local.day} {local:%b %H:%M}"


# a time to come: the hour today, the day and hour later
def until(at: datetime, now: datetime, zone: ZoneInfo) -> str:
    local = at.astimezone(zone)
    return f"{local:%H:%M}" if local.date() == now.astimezone(zone).date() else f"{local:%a %H:%M}"


# the time a screen is drawn and the owner's time zone
@dataclass(slots=True, frozen=True)
class Moment:
    now: datetime
    zone: ZoneInfo

    def ago(self, at: str) -> str:
        return ago(datetime.fromisoformat(at), self.now, self.zone)

    def until(self, at: datetime) -> str:
        return until(at, self.now, self.zone)
