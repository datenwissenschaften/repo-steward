from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Way = Literal["up", "down"]
ARROWS = {"up": "▲", "down": "▼", "flat": "▬"}
GOOD, BAD, FLAT = "🟢", "🔴", "⚪"
# an en dash, written as its escape so the source has no character that looks like a hyphen
MISSING = "\u2013"
ATTACHED_UNITS = ("%",)
Cell = str | float | None


class Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Metric(Shape):
    label: str
    yesterday: float | None
    rolling_7d: float | None
    change_percent: float | None
    direction: Literal["up", "down", "flat"] | None
    good_when: Way
    unit: str


class Metrics(Shape):
    name: str
    items: list[Metric]


class Table(Shape):
    name: str
    columns: list[str] = Field(min_length=1)
    rows: list[list[Cell]]

    @model_validator(mode="after")
    def rectangular(self) -> "Table":
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError(f"every row of {self.name} needs one cell per column")
        return self


# the day the numbers are for joins the card's title; null when the report is not about one day
class Report(Shape):
    day: date | None
    groups: list[Metrics | Table]


def number(value: float) -> str:
    return f"{value:,.0f}" if value == int(value) else f"{value:,.2f}".rstrip("0").rstrip(".")


def amount(value: float | None, unit: str) -> str:
    if value is None:
        return MISSING
    if not unit or unit in ATTACHED_UNITS:
        return f"{number(value)}{unit}"
    return f"{number(value)} {unit}"


# a rise from a week of zeros has a direction but no percentage
def change(metric: Metric) -> str:
    if metric.direction is None:
        return MISSING
    colour = FLAT if metric.direction == "flat" else GOOD if metric.direction == metric.good_when else BAD
    shown = f"{colour} {ARROWS[metric.direction]}"
    if metric.change_percent is None:
        return shown
    return f"{shown} {f'{metric.change_percent:+,.1f}'.removesuffix('.0')}%"


def metric_line(metric: Metric) -> str:
    shown = f"{metric.label}: **{amount(metric.yesterday, metric.unit)}**"
    return f"{shown} · 7-day {amount(metric.rolling_7d, metric.unit)} · {change(metric)}"


def cell(value: Cell) -> str:
    if value is None:
        return MISSING
    return value if isinstance(value, str) else number(value)


def row_line(columns: list[str], row: list[Cell]) -> str:
    rest = (f"{column} {cell(value)}" for column, value in zip(columns[1:], row[1:], strict=True))
    return " · ".join([f"**{cell(row[0])}**", *rest])


def group_lines(group: Metrics | Table) -> list[str]:
    if isinstance(group, Metrics):
        return [metric_line(item) for item in group.items]
    return [row_line(group.columns, row) for row in group.rows]


# a markdown line break keeps a group in one text
def group_text(group: Metrics | Table) -> str:
    return "  \n".join([f"**{group.name}**", *group_lines(group)])
