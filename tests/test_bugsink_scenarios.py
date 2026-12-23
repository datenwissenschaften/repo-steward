import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

import httpx
import pytest
from pytest_bdd import given, parsers, scenarios, then, when

from repo_steward.bugsink import Bugsink
from repo_steward.config import Bugsink as Settings

scenarios("bugsink.feature")

API = "https://bugs.example.com/api/canonical/0"
SLUGS = ("retro-speedlab-backend", "retro-speedlab-ops", "datenwissenschaften-infrastructure")


class FakeServer:
    def __init__(self) -> None:
        self.projects = [
            {"id": number, "name": slug, "slug": slug, "stored_event_count": 1}
            for number, slug in enumerate(SLUGS, start=1)
        ]
        self.sent: list[str] = []

    def issue(self, project: int) -> dict[str, Any]:
        return {
            "id": f"issue-{project}",
            "project": project,
            "friendly_id": f"{SLUGS[project - 1].upper()}-1",
            "calculated_type": "Error",
            "calculated_value": "boom",
            "first_seen": "2026-12-23T08:00:00Z",
            "last_seen": "2026-12-23T08:00:00Z",
            "digested_event_count": 1,
            "is_resolved": False,
            "is_muted": False,
        }

    def respond(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix(httpx.URL(API).path)
        if request.method == "POST":
            self.sent.append(path)
            return httpx.Response(200, json={"name": "created", "dsn": "dsn"})
        if path == "/projects/":
            return httpx.Response(200, json={"results": self.projects, "next": None})
        if path == "/issues/":
            return httpx.Response(200, json={"results": [self.issue(int(request.url.params["project"]))], "next": None})
        if path.startswith("/issues/"):
            return httpx.Response(200, json=self.issue(int(path.split("-")[1].rstrip("/"))))
        if path == "/events/":
            return httpx.Response(200, json={"results": [{"id": "event"}], "next": None})
        return httpx.Response(200, text="Error\nframe")


@pytest.fixture
def server() -> FakeServer:
    return FakeServer()


@given("Bugsink holds the projects retro-speedlab-backend, retro-speedlab-ops and datenwissenschaften-infrastructure")
@given("each of them has one open issue")
def bugsink_holds() -> None:
    return None


@given(parsers.parse("the steward's projects start with {prefix}"), target_fixture="bugsink")
def steward_projects(server: FakeServer, prefix: str, monkeypatch: pytest.MonkeyPatch) -> Bugsink:
    bugsink = Bugsink(Settings(url=API, team="team", projects=(prefix,), server_projects=()), "token")
    transport = httpx.MockTransport(server.respond)
    monkeypatch.setattr(bugsink, "client", lambda: httpx.AsyncClient(base_url=API, transport=transport))
    return bugsink


def project_number(slug: str) -> int:
    return SLUGS.index(slug) + 1


def calls(bugsink: Bugsink, slug: str) -> dict[str, Callable[[], Coroutine[Any, Any, Any]]]:
    issue = f"issue-{project_number(slug)}"
    return {
        "issues": lambda: bugsink.open_issues(project_number(slug)),
        "stacktrace": lambda: bugsink.stacktrace(issue),
        "resolve": lambda: bugsink.settle(issue, "its cause is gone"),
        "resolve_fixed": lambda: bugsink.propose_fix(issue, "#12"),
        "create_project": lambda: bugsink.create_project(slug),
    }


@when("the steward polls Bugsink", target_fixture="seen")
def polls(bugsink: Bugsink) -> list[str]:
    return [project["slug"] for project, _ in asyncio.run(bugsink.watched())]


@when("a session lists the projects", target_fixture="seen")
def lists(bugsink: Bugsink) -> list[str]:
    return [project["slug"] for project in asyncio.run(bugsink.projects())]


@when(parsers.parse("a session calls {call} on {slug}"), target_fixture="outcome")
def session_calls(bugsink: Bugsink, call: str, slug: str) -> Exception | None:
    try:
        asyncio.run(calls(bugsink, slug)[call]())
    except ValueError as refused:
        return refused
    return None


@then(parsers.parse("it watches the issues of {first} and {second}"))
@then(parsers.parse("it sees {first} and {second}"))
def sees(seen: list[str], first: str, second: str) -> None:
    assert seen == [first, second]


@then(parsers.parse("the call is refused, naming {slug}"))
def refused(outcome: Exception | None, slug: str) -> None:
    assert outcome is not None
    assert slug in str(outcome).lower()


@then("nothing is sent to Bugsink")
def nothing_sent(server: FakeServer, bugsink: Bugsink) -> None:
    assert server.sent == []
    assert bugsink.fixed == []


@then("Bugsink resolves that issue")
def resolves(server: FakeServer, outcome: Exception | None) -> None:
    assert outcome is None
    assert server.sent == ["/issue-comments/", f"/issues/issue-{project_number('retro-speedlab-ops')}/resolve/"]
