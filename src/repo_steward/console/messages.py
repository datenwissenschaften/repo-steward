from repo_steward.console.a2ui import Component, card, column, menu, more, row, text
from repo_steward.console.brief import brief

HEADLINE = "headline"
WHY = "why"
ACTIONS = "actions"
NESTING = ("children", "child", "trigger", "content")


def body(parts: list[Component]) -> list[Component]:
    shown = [part for part in parts if part["id"] in top_level(parts)]
    return [card("root", "body"), column("body", [part["id"] for part in shown]), *parts]


# a row's buttons, a button's label and a dialog's content belong to their container, not to the card's column
def top_level(parts: list[Component]) -> set[str]:
    nested = set()
    for part in parts:
        for key in NESTING:
            found = part.get(key, [])
            nested.update(found if isinstance(found, list) else [found])
    return {part["id"] for part in parts} - nested


# markdown joins single lines into one paragraph, so each line of a text ends with a hard break
def hard_breaks(whole: str) -> str:
    return "  \n".join(whole.splitlines())


# what it is in one line, at most one line of why, and the whole text behind More
def told(headline: str, why: str | None, whole: str | None) -> list[Component]:
    parts = [text(HEADLINE, headline, "body")]
    if why is not None:
        parts.append(text(WHY, why, "body"))
    return parts if whole is None else [*parts, *more(hard_breaks(whole))]


def said(whole: str) -> list[Component]:
    found = brief(whole)
    return told(found.headline, found.why, found.more)


# one primary button, at most one more beside it, and the rest in a menu
def actions(shown: list[list[Component]], rest: list[list[Component]]) -> list[Component]:
    if len(shown) > 2:
        raise ValueError("a message shows at most two buttons; the rest go in its menu")
    if not shown and not rest:
        return []
    quiet = [[{**button[0], "variant": "borderless"}, *button[1:]] for button in rest]
    menu_parts = menu(quiet) if quiet else []
    ids = [button[0]["id"] for button in shown] + [part["id"] for part in menu_parts[:1]]
    return [row(ACTIONS, ids), *(part for button in shown for part in button), *menu_parts]
