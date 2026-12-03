import re

from repo_steward.environment import WORKSPACE

MESSAGE_LENGTH = 300
ELLIPSIS = " …"
BOUNDARIES = ("\n", ". ", " ")
ROOT = re.escape(WORKSPACE.as_posix())
WORKSPACE_LINK = re.compile(rf"\[([^\]]+)\]\({ROOT}/[^)]*\)")
WORKSPACE_PATH = re.compile(rf" *\(`?{ROOT}/[^\s`)]*`?\)| *`?{ROOT}/[^\s`)]*`?")


def stripped(text: str) -> str:
    return WORKSPACE_PATH.sub("", WORKSPACE_LINK.sub(r"\1", text))


def capped(text: str) -> str:
    if len(text) <= MESSAGE_LENGTH:
        return text
    kept = text[: MESSAGE_LENGTH - len(ELLIPSIS)]
    for boundary in BOUNDARIES:
        cut = kept.rfind(boundary)
        if cut >= MESSAGE_LENGTH // 2:
            return kept[: cut + len(boundary)].rstrip() + ELLIPSIS
    return kept + ELLIPSIS


def brief(text: str) -> str:
    lines = dict.fromkeys(line.rstrip() for line in stripped(text).splitlines() if line.strip())
    return capped("\n".join(lines))
