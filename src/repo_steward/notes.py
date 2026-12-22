WORKING_NOTE = "🔧 Working on it"
OPENED_NOTE = "🔀 Opened {url}"
MERGED_NOTE = "🔀 Merged {url}"
BUGSINK_CONFIRMS = ", waiting for Bugsink to confirm"
RED_NOTE = "⚠️ CI red on {url}: {runs}"
CONFLICT_NOTE = "⚠️ {url} conflicts with main; starting again from the current main"
RETRY_NOTE = "⚠️ {reason}; queued again"
REGRESSED_NOTE = "♻️ Regressed: Bugsink saw it again after it was resolved"
PAUSED_NOTE = "⏸️ Paused for the usage limit"
OWNER_NOTE = "🧑 {reason}"
FIXED_NOTE = "✅ Fixed {issue}: Bugsink resolved it"
NO_CHANGE = "The last run changed nothing"
DONE_MARK = "✅"
# an answer that starts with one of these already says what it is
ANSWER_MARKS = (DONE_MARK, "🧑", "⚠️")
OPENED_MARK = "🔀 Opened"
MERGED_MARK = "🔀 Merged"
# a step on the way, not a result: the digest leaves it out
UNDER_WAY = ("🔧", "⏳", OPENED_MARK)


def reason_of(summary: str | None) -> str:
    return NO_CHANGE if not summary else summary.strip().split("\n")[0].split(". ")[0]
