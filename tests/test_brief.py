import re

from repo_steward.console.brief import HEADLINE_WORDS, WHY_WORDS, Brief, brief
from repo_steward.prompt import CONSOLE

# the examples of the style guide, each a block quote
EXAMPLE = re.compile(r"(?:^> .*\n?)+", re.MULTILINE)


def examples() -> list[str]:
    found = EXAMPLE.findall(CONSOLE.read_text(encoding="utf-8"))
    return ["\n".join(line.removeprefix("> ") for line in block.splitlines()) for block in found]


def test_every_example_of_the_style_guide_reads_as_a_headline_and_a_why() -> None:
    shown = [brief(example) for example in examples()]

    assert len(shown) == 3
    assert all(len(told.headline.split()) <= HEADLINE_WORDS for told in shown)
    assert all(told.why is not None and len(told.why.split()) <= WHY_WORDS for told in shown)
    assert [told.more is None for told in shown] == [True, True, False]


def test_a_short_message_stays_as_it_is() -> None:
    assert brief("🧑 Add `UPTIME_URL` to the vault.") == Brief("🧑 Add `UPTIME_URL` to the vault.", None, None)


def test_workspace_paths_go_and_their_links_keep_the_label() -> None:
    text = (
        "Recorded it in the [maintainer report](/workspace/agent/reports/2026-12-02T1906.md). "
        "The log is `/workspace/logs/inbox.log` (/workspace/agent/x.md)."
    )

    assert brief(text) == Brief("Recorded it in the maintainer report. The log is.", None, None)


def test_repeated_and_blank_lines_are_shown_once_and_a_bullet_reads_as_the_why() -> None:
    assert brief("🔧 Working on it\n\n🔧 Working on it\n- one\n- one\n- two") == Brief(
        "🔧 Working on it", "one", "🔧 Working on it\n- one\n- two"
    )


def test_a_long_first_line_is_summarized_at_its_first_clause_and_never_cut() -> None:
    plan = (
        "Website on Reflex: port web/site (home, games, records, shop), same brand look (palette, fonts, robots), "
        "and one deploy for both."
    )
    sentences = " ".join(["The secrets sync failed once at 21:02."] * 12)

    assert brief(plan) == Brief("Website on Reflex", None, plan)
    assert brief(sentences).headline == "The secrets sync failed once at 21:02."
    assert "…" not in brief(plan).headline + brief(sentences).headline


def test_a_long_line_without_a_clause_stays_whole() -> None:
    words = " ".join(["word"] * 30)

    assert brief(words) == Brief(words, None, None)


def test_raw_addresses_become_link_chips() -> None:
    text = "🔀 Opened https://github.com/acme/game/pull/41\nPull request: <https://github.com/acme/game/pull/42>"

    assert brief(text) == Brief(
        "🔀 Opened [PR #41](https://github.com/acme/game/pull/41)",
        "Pull request: [PR #42](https://github.com/acme/game/pull/42)",
        None,
    )
    assert brief("See https://status.example.com/incidents/7.").headline == (
        "See [status.example.com](https://status.example.com/incidents/7.)"
    )
