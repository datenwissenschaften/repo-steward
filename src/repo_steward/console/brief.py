import re
from dataclasses import dataclass

from repo_steward.environment import WORKSPACE
from repo_steward.github import PULL_URL

# a headline the owner reads at a glance; a longer first line ends at its first clause
HEADLINE_WORDS = 12
# a clause shorter than this, such as the "2." of a numbered step, does not end the headline
CLAUSE_WORDS = 3
WHY_WORDS = 25
BULLET = re.compile(r"^[-*•]\s+")
CLAUSE = re.compile(r"(?<=[:;.!?])\s+")
# the dot of a numbered step such as "2." ends no clause
NUMBERED = re.compile(r"^\d+\.$")
ROOT = re.escape(WORKSPACE.as_posix())
WORKSPACE_LINK = re.compile(rf"\[([^\]]+)\]\({ROOT}/[^)]*\)")
WORKSPACE_PATH = re.compile(rf" *\(`?{ROOT}/[^\s`)]*`?\)| *`?{ROOT}/[^\s`)]*`?")
# a bare address, not the target of a markdown link and not inside code
BARE_URL = re.compile(r"(?<![(`\w])<?(https://[^\s<>`)]+)>?")
PULL_CHIP = "[PR #{number}]({url})"
LINK_CHIP = "[{host}]({url})"


@dataclass(slots=True, frozen=True)
class Brief:
    headline: str
    why: str | None
    more: str | None


def stripped(text: str) -> str:
    return WORKSPACE_PATH.sub("", WORKSPACE_LINK.sub(r"\1", text))


def chip(url: str) -> str:
    found = PULL_URL.fullmatch(url)
    if found is not None:
        return PULL_CHIP.format(number=found[2], url=url)
    return LINK_CHIP.format(host=url.removeprefix("https://").split("/")[0], url=url)


# raw addresses become link chips: a pull request as PR #41, any other page as its host
def linked(text: str) -> str:
    return BARE_URL.sub(lambda found: chip(found[1]), text)


def lines_of(text: str) -> list[str]:
    return list(dict.fromkeys(line.strip() for line in linked(stripped(text)).splitlines() if line.strip()))


def words(line: str) -> int:
    return len(line.split())


def headline_of(line: str) -> str:
    if words(line) <= HEADLINE_WORDS:
        return line
    for found in CLAUSE.finditer(line):
        head = line[: found.start()]
        if words(head) >= CLAUSE_WORDS and not NUMBERED.fullmatch(head.split()[-1]):
            return head.removesuffix(":").removesuffix(";")
    return line


# the first line says what it is, a short second line says why, and the whole text waits behind More
def brief(text: str) -> Brief:
    lines = lines_of(text)
    if not lines:
        return Brief("", None, None)
    headline = headline_of(lines[0])
    second = BULLET.sub("", lines[1]) if len(lines) > 1 else None
    why = second if second is not None and words(second) <= WHY_WORDS else None
    told = [headline] if why is None else [headline, lines[1]]
    return Brief(headline, why, None if told == lines else "\n".join(lines))
