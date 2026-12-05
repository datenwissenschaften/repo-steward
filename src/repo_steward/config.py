import os
import re
from datetime import datetime, time, timedelta
from pathlib import Path
from string import Formatter
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

REFERENCE = re.compile(r"\$\{(\w+)\}")
REPOSITORY = r"^[\w.-]+/[\w.-]+$"
COLOR = r"^#[0-9a-fA-F]{6}$"
FIELD_NAME = r"^[a-z][a-z0-9_]*$"
# the action that sends a form carries its shortcut's index under this name, next to the fields
SHORTCUT = "shortcut"
# a relative path in the config is relative to the config file's folder, which loading passes as this context
FOLDER = "folder"
FONT_SUFFIX = ".woff2"


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Repository(Section):
    name: str = Field(pattern=REPOSITORY)
    owner: str
    issue_label: str
    branch_prefix: str = Field(pattern=r"^[\w.-]+/$")
    owner_paths: tuple[str, ...] = Field(min_length=1)
    rules: str
    brief: str
    skills: str | None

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
    # how long a session waits for the owner's answers to its interview before it goes on with its recommendation
    interview_minutes: int = Field(gt=0)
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


class Theme(Section):
    scheme: Literal["light", "dark"]
    accent: str = Field(pattern=COLOR)
    on_accent: str = Field(pattern=COLOR)
    background: str = Field(pattern=COLOR)
    surface: str = Field(pattern=COLOR)
    text: str = Field(pattern=COLOR)
    # the font of headings and buttons, a .woff2 file the steward serves itself
    heading_font: Path | None
    scanlines: bool

    @field_validator("heading_font")
    @classmethod
    def font_file(cls, font: Path | None, info: ValidationInfo) -> Path | None:
        if font is None:
            return None
        if not font.is_absolute():
            if info.context is None or FOLDER not in info.context:
                raise ValueError(f"the heading font {font} is relative, but no config folder was given")
            font = info.context[FOLDER] / font
        if font.suffix != FONT_SUFFIX or not font.is_file():
            raise ValueError(f"the heading font {font} is no {FONT_SUFFIX} file")
        return font


class TextInput(Section):
    kind: Literal["text", "long_text"]
    name: str = Field(pattern=FIELD_NAME)
    label: str


class ChoiceInput(Section):
    kind: Literal["choice"]
    name: str = Field(pattern=FIELD_NAME)
    label: str
    options: tuple[str, ...] = Field(min_length=1)


class FormShortcut(Section):
    kind: Literal["form"]
    label: str
    fields: tuple[Annotated[TextInput | ChoiceInput, Field(discriminator="kind")], ...] = Field(min_length=1)
    request: str

    @model_validator(mode="after")
    def fillable(self) -> "FormShortcut":
        names = [field.name for field in self.fields]
        if SHORTCUT in names or len(set(names)) != len(names):
            raise ValueError(f"the fields of {self.label} need unique names other than {SHORTCUT}")
        named = {name for _, name, _, _ in Formatter().parse(self.request) if name is not None}
        if lacking := sorted(named - set(names)):
            raise ValueError(f"the request of {self.label} names {', '.join(lacking)}, which the form lacks")
        return self


class ReportShortcut(Section):
    kind: Literal["report"]
    label: str
    url: str = Field(pattern=r"^https://")
    key_env: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")


Shortcut = Annotated[FormShortcut | ReportShortcut, Field(discriminator="kind")]


class Console(Section):
    url: str = Field(pattern=r"^https://[\w.-]+(:\d+)?$")
    owner: str = Field(pattern=r"^\d+$")
    theme: Theme | None
    # the owner's time zone: the console says older times in it
    time_zone: ZoneInfo
    shortcuts: tuple[Shortcut, ...]


class Bugsink(Section):
    url: str
    team: str
    server_projects: tuple[str, ...]


class Ops(Section):
    table: str


class Config(Section):
    repository: Repository
    git: GitIdentity
    sessions: Sessions
    quiet: QuietWindows
    backend: Backend
    plans: Plans
    console: Console
    bugsink: Bugsink | None
    ops: Ops | None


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
    return Config.model_validate(expanded(document, dict(os.environ)), context={FOLDER: path.parent})
