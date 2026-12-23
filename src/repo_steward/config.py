import os
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

REFERENCE = re.compile(r"\$\{(\w+)\}")
REPOSITORY = r"^[\w.-]+/[\w.-]+$"
SNOWFLAKE = r"^\d+$"


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Repository(Section):
    name: str = Field(pattern=REPOSITORY)
    owner: str
    issue_label: str
    branch_prefix: str = Field(pattern=r"^[\w.-]+/$")
    rules: str
    brief: str
    skills: str | None
    # the product's goal metric: every change users see is tested on it
    north_star: str | None

    @property
    def short_name(self) -> str:
        return self.name.split("/")[-1]


class GitIdentity(Section):
    name: str
    email: str

    def environment(self) -> dict[str, str]:
        return {
            "GIT_AUTHOR_NAME": self.name,
            "GIT_AUTHOR_EMAIL": self.email,
            "GIT_COMMITTER_NAME": self.name,
            "GIT_COMMITTER_EMAIL": self.email,
        }


class Sessions(Section):
    model: str
    summary_model: str
    minutes: int = Field(gt=0)
    poll_seconds: int = Field(gt=0)
    readable: tuple[Path, ...]


class QuietWindows(Section):
    starts: tuple[time, ...]
    minutes: int = Field(ge=0)

    # YAML 1.1 reads an unquoted 1:35 as the number 95
    @field_validator("starts", mode="before")
    @classmethod
    def quoted(cls, starts: list[Any]) -> list[Any]:
        if not all(isinstance(start, str) for start in starts):
            raise ValueError("write each start as a quoted time such as '01:35'")
        return starts

    def blocks(self, now: datetime) -> bool:
        length = timedelta(minutes=self.minutes)
        return any(since_last(start, now) < length for start in self.starts)


class Backend(Section):
    url: str
    record_runs: bool


class Plans(Section):
    hold_url: str | None


class Discord(Section):
    # the owner's channel: requests come in there, the digest and the steward's escalations go out
    channel: str = Field(pattern=SNOWFLAKE)
    owner: str = Field(pattern=SNOWFLAKE)
    time_zone: ZoneInfo
    # the local hour of the daily digest, in the owner's time zone
    digest_hour: int = Field(ge=0, le=23)


class Bugsink(Section):
    url: str
    team: str
    # prefixes of the short ids of the steward's own projects; every other project of the team is out of its reach
    projects: tuple[str, ...] = Field(min_length=1)
    server_projects: tuple[str, ...]


class Ops(Section):
    table: str


# a green pull request that touches one of the paths merges only once the command, fed the review on stdin, approves
class Review(Section):
    paths: tuple[str, ...] = Field(min_length=1)
    command: tuple[str, ...] = Field(min_length=1)


class Config(Section):
    repository: Repository
    git: GitIdentity
    sessions: Sessions
    quiet: QuietWindows
    backend: Backend
    plans: Plans
    discord: Discord
    bugsink: Bugsink | None
    ops: Ops | None
    review: Review | None


def since_last(start: time, now: datetime) -> timedelta:
    return (now - now.replace(hour=start.hour, minute=start.minute, second=0, microsecond=0)) % timedelta(days=1)


def expanded(value: Any, environment: dict[str, str]) -> Any:
    if isinstance(value, dict):
        return {key: expanded(kept, environment) for key, kept in value.items()}
    if isinstance(value, list):
        return [expanded(kept, environment) for kept in value]
    if not isinstance(value, str):
        return value
    missing = [name for name in REFERENCE.findall(value) if name not in environment]
    if missing:
        raise ValueError(f"the configuration names {', '.join(missing)}, which the environment does not set")
    return REFERENCE.sub(lambda found: environment[found[1]], value)


def load_config(path: Path) -> Config:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Config.model_validate(expanded(document, dict(os.environ)))
