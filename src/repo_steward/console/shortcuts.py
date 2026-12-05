from typing import Any

import httpx
from loguru import logger

from repo_steward.config import SHORTCUT, ChoiceInput, FormShortcut, ReportShortcut, Shortcut, TextInput
from repo_steward.console.a2ui import Component, FieldVariant, Surface, bound, choice, event_button, field, row, text
from repo_steward.console.messages import body
from repo_steward.console.report import Report, group_text
from repo_steward.environment import secret

REPORT = "report-{index}"
INPUT = "form_{name}"
FORM = "form"
TIMEOUT_SECONDS = 15.0
FILL_IN = "Fill in every field first."
UNLOADED = "⚠️ {label} could not be loaded: {reason}"
VARIANTS: dict[str, FieldVariant] = {"text": "shortText", "long_text": "longText"}


def path_of(name: str) -> str:
    return f"/{FORM}/{name}"


def form_input(item: TextInput | ChoiceInput) -> Component:
    if isinstance(item, ChoiceInput):
        return choice(INPUT.format(name=item.name), item.label, item.options, path_of(item.name))
    return field(INPUT.format(name=item.name), item.label, path_of(item.name), VARIANTS[item.kind])


def form_parts(index: int, form: FormShortcut) -> list[Component]:
    sent = {SHORTCUT: index, **{item.name: bound(path_of(item.name)) for item in form.fields}}
    send = event_button("form_send", "Send", "primary", "shortcut_send", sent)
    cancel = event_button("form_cancel", "Cancel", "borderless", "shortcut_close", {SHORTCUT: index})
    inputs = [form_input(item) for item in form.fields]
    actions = row("form_actions", [send[0]["id"], cancel[0]["id"]])
    return [text("form_heading", f"**{form.label}**", "body"), *inputs, actions, *send, *cancel]


def empty_form(form: FormShortcut) -> dict[str, Any]:
    return {FORM: {item.name: [] if isinstance(item, ChoiceInput) else "" for item in form.fields}}


# a choice arrives as the list of its picked options
def filled(value: Any) -> str:
    return ", ".join(str(part).strip() for part in value) if isinstance(value, list) else str(value).strip()


def report_card(index: int, label: str, texts: list[str]) -> Surface:
    shown = [text("title", f"**{label}**", "body"), *(text(f"group_{n}", said, "body") for n, said in enumerate(texts))]
    refresh = event_button("refresh", "Refresh", "default", "shortcut", {SHORTCUT: index})
    close = event_button("close", "Close", "borderless", "shortcut_close", {SHORTCUT: index})
    parts = [*shown, row("actions", [refresh[0]["id"], close[0]["id"]]), *refresh, *close]
    return Surface(REPORT.format(index=index), tuple(body(parts)), {})


class Shortcuts:
    """The owner's shortcuts beside New request: a form opens inline, a report fetches its JSON into a card."""

    def __init__(self, shortcuts: tuple[Shortcut, ...], transport: httpx.BaseTransport) -> None:
        self.shortcuts = shortcuts
        self.keys = {item.key_env: secret(item.key_env) for item in shortcuts if isinstance(item, ReportShortcut)}
        self.transport = transport
        self.open: int | None = None
        self.reports: dict[int, Surface] = {}

    def press(self, index: int) -> None:
        shortcut = self.shortcuts[index]
        if isinstance(shortcut, FormShortcut):
            self.open = index
            return
        title, texts = self.fetched(shortcut)
        self.reports[index] = report_card(index, title, texts)

    # the card's title and its texts: the report's groups, or why it could not be loaded
    def fetched(self, report: ReportShortcut) -> tuple[str, list[str]]:
        headers = {"Authorization": f"Bearer {self.keys[report.key_env]}"}
        try:
            with httpx.Client(transport=self.transport, timeout=TIMEOUT_SECONDS) as client:
                answer = client.get(report.url, headers=headers).raise_for_status()
            found = Report.model_validate(answer.json())
        except (httpx.HTTPError, ValueError) as error:
            logger.warning(f"The shortcut {report.label} could not load {report.url}: {error!r}")
            return report.label, [UNLOADED.format(label=report.label, reason=str(error).splitlines()[0])]
        title = report.label if found.day is None else f"{report.label} · {found.day.isoformat()}"
        return title, [group_text(group) for group in found.groups]

    # the filled-in request, or None while a field is empty
    def request(self, index: int, context: dict[str, Any]) -> str | None:
        form = self.shortcuts[index]
        if not isinstance(form, FormShortcut):
            raise ValueError(f"the shortcut {form.label} is a report, not a form")
        values = {item.name: filled(context[item.name]) for item in form.fields}
        if not all(values.values()):
            return None
        self.open = None
        return form.request.format(**values)

    def close(self, index: int) -> None:
        if self.open == index:
            self.open = None
        self.reports.pop(index, None)

    def compose_parts(self) -> tuple[list[Component], dict[str, Any]]:
        if not self.shortcuts:
            return [], {}
        buttons = [
            part
            for index, shortcut in enumerate(self.shortcuts)
            for part in event_button(f"shortcut_{index}", shortcut.label, "default", "shortcut", {SHORTCUT: index})
        ]
        shown = [row("shortcuts", [part["id"] for part in buttons if part["component"] == "Button"]), *buttons]
        index = self.open
        form = None if index is None else self.shortcuts[index]
        if index is None or not isinstance(form, FormShortcut):
            return shown, {}
        return [*shown, *form_parts(index, form)], empty_form(form)
