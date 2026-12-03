from typing import Any

COMPONENTS_V2 = 1 << 15
ACTION_ROW = 1
BUTTON = 2
TEXT_DISPLAY = 10
SEPARATOR = 14
CONTAINER = 17
PRIMARY = 1
SECONDARY = 2
SUCCESS = 3
DANGER = 4
LINK = 5
SMALL_SPACING = 1
PREFIX = "maintainer"
SUBTEXT = "-# "
LONGEST_LABEL = 80
NOTE_LENGTH = 3900
Component = dict[str, Any]


def text(content: str) -> Component:
    return {"type": TEXT_DISPLAY, "content": content}


def caption(content: str) -> Component:
    return text("\n".join(SUBTEXT + line for line in content.splitlines()))


def divided(parts: list[Component]) -> list[Component]:
    return [{"type": SEPARATOR, "divider": True, "spacing": SMALL_SPACING}, *parts] if parts else []


def button(surface: str, name: str, label: str, style: int) -> Component:
    return {"type": BUTTON, "style": style, "label": label[:LONGEST_LABEL], "custom_id": f"{PREFIX}:{surface}:{name}"}


def link(label: str, url: str) -> Component:
    return {"type": BUTTON, "style": LINK, "label": label[:LONGEST_LABEL], "url": url}


def row(buttons: list[Component]) -> list[Component]:
    return [{"type": ACTION_ROW, "components": buttons}] if buttons else []


def card(parts: list[Component]) -> Component:
    return {"flags": COMPONENTS_V2, "components": [{"type": CONTAINER, "components": parts}]}


def note(content: str) -> Component:
    return {"flags": COMPONENTS_V2, "components": [text(content[:NOTE_LENGTH])]}
