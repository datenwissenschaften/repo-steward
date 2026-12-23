import json
from pathlib import Path
from typing import Any

from repo_steward.config import Config
from repo_steward.github import instructions, own_pulls, red_checks
from repo_steward.repos import Repo

PROMPTS = Path(__file__).with_name("prompts")
SESSION = PROMPTS / "SESSION.md"
BUGSINK = PROMPTS / "BUGSINK.md"
SERVERS = PROMPTS / "SERVERS.md"
# how every text for the owner reads, and when to escalate; sessions and summaries both follow it
DISCORD = PROMPTS / "DISCORD.md"
ALERTS = ", the open errors in Bugsink"
NORTH_STAR = (
    "The product's goal metric is {metric}. Put changes users see behind a variant measured on it wherever possible,"
    " and name the test that runs in the report.\n\n"
)
OPS_RULE = "; the ops tools are the only way to a server"
JSON_INDENT = 2


def quoted(items: list[Any]) -> str:
    return f"```json\n{json.dumps(items, indent=JSON_INDENT, ensure_ascii=True)}\n```"


def section(path: Path, shown: bool) -> str:
    return path.read_text(encoding="utf-8") if shown else ""


def render(config: Config, repo: Repo, token: str, message: str | None, report: Path) -> str:
    settings = config.repository
    asked = [{"request": message}] if message is not None else []
    issues = instructions(token, repo.repository, settings.owner, settings.issue_label)
    pulls = own_pulls(token, repo.repository, settings.branch_prefix)
    return SESSION.read_text(encoding="utf-8").format(
        repository=repo.repository,
        brief=(repo.path / settings.brief).read_text(encoding="utf-8").strip(),
        north_star=NORTH_STAR.format(metric=settings.north_star) if settings.north_star is not None else "",
        alerts=ALERTS if config.bugsink is not None else "",
        bugsink=section(BUGSINK, config.bugsink is not None),
        servers=section(SERVERS, config.ops is not None),
        discord=DISCORD.read_text(encoding="utf-8"),
        ops_rule=OPS_RULE if config.ops is not None else "",
        rules=repo.rules,
        path=repo.path,
        checks="\n".join(f"- `{check}`" for check in repo.checks),
        instructions=quoted([*asked, *issues]),
        proposals=quoted([{"title": pull["title"], "url": pull["html_url"]} for pull in pulls]),
        ci=quoted(red_checks(token, repo.repository)),
        report=report,
        minutes=config.sessions.minutes,
    )
