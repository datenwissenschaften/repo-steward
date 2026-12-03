from repo_steward.bugsink import TRACE_GAP, TRACE_HEAD, TRACE_TAIL, shortened


def test_a_long_stack_trace_keeps_the_error_and_the_innermost_frames() -> None:
    trace = "E" * TRACE_HEAD + "outer" * 10000 + "I" * TRACE_TAIL

    assert shortened(trace) == "E" * TRACE_HEAD + TRACE_GAP + "I" * TRACE_TAIL


def test_a_short_stack_trace_stays_whole() -> None:
    assert shortened("ValueError\nframe") == "ValueError\nframe"
