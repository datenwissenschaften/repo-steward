import asyncio
import json

import httpx
import pytest

from repo_steward.bugsink import SETTLED, TRACE_GAP, TRACE_HEAD, TRACE_TAIL, Bugsink, shortened
from repo_steward.config import Bugsink as Settings


def test_a_long_stack_trace_keeps_the_error_and_the_innermost_frames() -> None:
    trace = "E" * TRACE_HEAD + "outer" * 10000 + "I" * TRACE_TAIL

    assert shortened(trace) == "E" * TRACE_HEAD + TRACE_GAP + "I" * TRACE_TAIL


def test_a_short_stack_trace_stays_whole() -> None:
    assert shortened("ValueError\nframe") == "ValueError\nframe"


def test_an_issue_that_needs_no_code_change_is_resolved_with_its_reason(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, str]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/projects/"):
            return httpx.Response(200, json={"results": [{"id": 1, "slug": "retro-speedlab-ops"}], "next": None})
        if request.method == "GET":
            return httpx.Response(200, json={"id": "a1b2", "project": 1})
        sent.append((request.url.path, request.content.decode()))
        return httpx.Response(200)

    settings = Settings(
        url="https://bugs.example.com/api/canonical/0", team="team", projects=("RETRO-SPEEDLAB-",), server_projects=()
    )
    bugsink = Bugsink(settings, "t")
    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(bugsink, "client", lambda: httpx.AsyncClient(base_url=bugsink.api, transport=transport))

    asyncio.run(bugsink.settle("a1b2", "the lake outage is over"))

    comment = {"issue": "a1b2", "comment": f"{SETTLED}the lake outage is over"}
    assert sent == [
        ("/api/canonical/0/issue-comments/", json.dumps(comment, separators=(",", ":"))),
        ("/api/canonical/0/issues/a1b2/resolve/", "{}"),
    ]
