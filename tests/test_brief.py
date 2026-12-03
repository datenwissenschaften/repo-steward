from repo_steward.interface.brief import ELLIPSIS, MESSAGE_LENGTH, brief


def test_a_short_message_stays_as_it_is() -> None:
    assert brief("🧑 Needs the owner: Add `UPTIME_URL` to the vault.") == (
        "🧑 Needs the owner: Add `UPTIME_URL` to the vault."
    )


def test_workspace_paths_go_and_their_links_keep_the_label() -> None:
    text = (
        "Recorded it in the [maintainer report](/workspace/agent/reports/2026-12-02T1906.md). "
        "The log is `/workspace/logs/inbox.log` (/workspace/agent/x.md)."
    )

    assert brief(text) == "Recorded it in the maintainer report. The log is."


def test_repeated_and_blank_lines_are_shown_once() -> None:
    assert brief("🔧 Working on it\n\n🔧 Working on it\n- one\n- one\n- two") == "🔧 Working on it\n- one\n- two"


def test_a_long_message_ends_at_the_last_whole_line_within_the_limit() -> None:
    first = "🧑 Needs the owner: Add `UPTIME_URL` to the vault."
    text = "\n".join([first, f"- {'a' * 200}", f"- {'b' * 200}"])

    assert brief(text) == f"{first}\n- {'a' * 200}{ELLIPSIS}"


def test_a_long_line_ends_at_its_last_whole_sentence_then_word() -> None:
    sentences = " ".join(["The secrets sync failed once at 21:02."] * 12)
    words = " ".join(["word"] * 100)

    assert brief(sentences).endswith(f"21:02.{ELLIPSIS}")
    assert brief(words).endswith(f"word{ELLIPSIS}")
    assert max(len(brief(sentences)), len(brief(words)), len(brief("x" * 400))) <= MESSAGE_LENGTH
