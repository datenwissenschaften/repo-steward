from dataclasses import dataclass

from repo_steward.agent import SKILLS
from repo_steward.repos import ORIGIN_MAIN, Repo, agent_git

APPROVE = "APPROVE"
APPROVED = "{reviewer} approved {commit}"
DIFF_LENGTH = 80000
METHOD = SKILLS / "ponytail-review" / "SKILL.md"
PROMPT = """You are the independent reviewer of a commit that the maintainer's Claude session made in {repository}:
{commit}, on top of {base}. No command can run in this review, so review from the material below only.

The diff, with every changed function in full:

```diff
{diff}
```

The session's report, which becomes the pull request description:

{report}

The repository's rules:

{rules}

Your review method:

{method}

You are read-only: never edit a file, commit, push, deploy or change Bugsink. Approve only when the change is correct,
solves the problem the report states, follows the repository's rules, and its tests cover the changed behaviour. The
verdict is APPROVE or REJECT; the reason is one or two plain sentences for the owner and never repeats a secret."""


@dataclass(slots=True, frozen=True)
class Verdict:
    reviewer: str
    approved: bool
    reason: str


def prompt(repo: Repo, commit: str, report: str) -> str:
    diff = agent_git(repo, "diff", "--no-ext-diff", "--no-textconv", "--function-context", f"{ORIGIN_MAIN}...{commit}")
    shown = diff if len(diff) <= DIFF_LENGTH else f"{diff[:DIFF_LENGTH]}\n... the diff is cut here for its length"
    return PROMPT.format(
        repository=repo.repository,
        commit=commit,
        base=ORIGIN_MAIN,
        diff=shown,
        report=report,
        rules=agent_git(repo, "show", f"{ORIGIN_MAIN}:{repo.rules}"),
        method=METHOD.read_text(encoding="utf-8"),
    )
