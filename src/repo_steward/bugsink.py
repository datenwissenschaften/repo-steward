import json
from typing import Any

import httpx
from claude_agent_sdk import McpSdkServerConfig, create_sdk_mcp_server, tool
from loguru import logger

from repo_steward import config

SERVER_NAME = "bugsink"
TIMEOUT_SECONDS = 30.0
VALUE_SHOWN = 300
TRACE_HEAD = 1000
TRACE_TAIL = 15000
TRACE_GAP = "\n\n[... outer frames left out ...]\n\n"
ISSUE_FIELDS = ("id", "friendly_id", "calculated_type", "first_seen", "last_seen", "digested_event_count")
PROJECT_FIELDS = ("id", "name", "slug", "stored_event_count")
VISIBILITY = "team_members"
SETTLED = "Resolved by the maintainer, no code change needed: "
TOOL_NAMES = ("projects", "issues", "stacktrace", "resolve_fixed", "resolve", "create_project")
ALLOWED_TOOLS = [f"mcp__{SERVER_NAME}__{name}" for name in TOOL_NAMES]


def answer(value: Any) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}]}


def shown_issue(issue: dict[str, Any]) -> dict[str, Any]:
    return {**{field: issue[field] for field in ISSUE_FIELDS}, "value": issue["calculated_value"][:VALUE_SHOWN]}


def bugsink_client(api: str, token: str, timeout_seconds: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=api, headers={"Authorization": f"Bearer {token}"}, timeout=timeout_seconds)


async def every_page(client: httpx.AsyncClient, path: str, params: dict[str, str | int]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    while True:
        page = (await client.get(path, params=params)).raise_for_status().json()
        results.extend(page["results"])
        if page["next"] is None:
            return results
        params = {**params, "cursor": httpx.URL(page["next"]).params["cursor"]}


def shortened(trace: str) -> str:
    if len(trace) <= TRACE_HEAD + TRACE_TAIL:
        return trace
    return trace[:TRACE_HEAD] + TRACE_GAP + trace[-TRACE_TAIL:]


def short_prefix(name: str) -> str:
    return f"{name.upper()}-"


class Bugsink:
    def __init__(self, settings: config.Bugsink, token: str) -> None:
        self.api = settings.url
        self.team = settings.team
        self.prefixes = settings.projects
        self.token = token
        self.fixed: list[str] = []

    def client(self) -> httpx.AsyncClient:
        return bugsink_client(self.api, self.token, TIMEOUT_SECONDS)

    async def pages(self, path: str, params: dict[str, str | int]) -> list[dict[str, Any]]:
        async with self.client() as bugsink:
            return await every_page(bugsink, path, params)

    async def send(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        async with self.client() as bugsink:
            response = await bugsink.post(path, json=body)
            response.raise_for_status()
        return response.json() if response.content else {}

    def owns(self, short_id: str) -> bool:
        return short_id.startswith(self.prefixes)

    def ours(self, name: str) -> bool:
        return self.owns(short_prefix(name))

    def owned(self, name: str) -> None:
        if not self.ours(name):
            raise ValueError(f"{name} is not one of this steward's Bugsink projects")

    async def projects(self) -> list[dict[str, Any]]:
        return [project for project in await self.pages("/projects/", {}) if self.ours(project["slug"])]

    async def owned_project(self, project: int) -> None:
        every = {found["id"]: found["slug"] for found in await self.pages("/projects/", {})}
        self.owned(every[project] if project in every else str(project))

    async def owned_issue(self, issue: str) -> None:
        async with self.client() as bugsink:
            found = (await bugsink.get(f"/issues/{issue}/")).raise_for_status().json()
        await self.owned_project(found["project"])

    async def comment(self, issue: str, comment: str) -> None:
        await self.send("/issue-comments/", {"issue": issue, "comment": comment})

    async def propose_fix(self, issue: str, fix: str) -> None:
        await self.owned_issue(issue)
        await self.comment(issue, f"Fix proposed by the maintainer: {fix}")
        self.fixed.append(issue)

    async def settle(self, issue: str, reason: str) -> None:
        await self.owned_issue(issue)
        await self.comment(issue, SETTLED + reason)
        await self.send(f"/issues/{issue}/resolve/", {})

    async def history(self, issue: str) -> list[dict[str, Any]]:
        return await self.pages("/issue-history/", {"issue": issue, "order": "asc"})

    async def stacktrace(self, issue: str) -> str:
        await self.owned_issue(issue)
        events = await self.pages("/events/", {"issue": issue, "order": "desc"})
        async with self.client() as bugsink:
            response = await bugsink.get(f"/events/{events[0]['id']}/stacktrace/")
            response.raise_for_status()
        return shortened(response.text)

    async def newest_event(self, issue: str) -> dict[str, Any]:
        async with self.client() as bugsink:
            listed = await bugsink.get("/events/", params={"issue": issue, "order": "desc"})
            newest = listed.raise_for_status().json()["results"][0]
            response = await bugsink.get(f"/events/{newest['id']}/")
            response.raise_for_status()
        event: dict[str, Any] = response.json()
        return event

    async def watched(self) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        found: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for project in await self.projects():
            issues = await self.pages("/issues/", {"project": project["id"]})
            found += [(project, issue) for issue in issues if not issue["is_resolved"] and not issue["is_muted"]]
        return found

    async def open_issues(self, project: int) -> list[dict[str, Any]]:
        await self.owned_project(project)
        found = await self.pages("/issues/", {"project": project, "sort": "last_seen", "order": "desc"})
        return [shown_issue(issue) for issue in found if not issue["is_resolved"] and not issue["is_muted"]]

    async def create_project(self, name: str) -> dict[str, str]:
        self.owned(name)
        created = await self.send("/projects/", {"name": name, "team": self.team, "visibility": VISIBILITY})
        logger.info(f"Bugsink project {name} created")
        return {"name": created["name"], "dsn": created["dsn"]}


def bugsink_server(bugsink: Bugsink) -> McpSdkServerConfig:
    @tool("projects", "List this steward's Bugsink projects, one per component.", {})
    async def projects(arguments: dict[str, Any]) -> dict[str, Any]:
        found = await bugsink.projects()
        return answer([{field: project[field] for field in PROJECT_FIELDS} for project in found])

    @tool("issues", "List the open issues of one Bugsink project, newest first.", {"project": int})
    async def issues(arguments: dict[str, Any]) -> dict[str, Any]:
        return answer(await bugsink.open_issues(arguments["project"]))

    @tool("stacktrace", "Show the stack trace of the newest event of an issue.", {"issue": str})
    async def stacktrace(arguments: dict[str, Any]) -> dict[str, Any]:
        return answer(await bugsink.stacktrace(arguments["issue"]))

    @tool(
        "resolve_fixed",
        "Name an issue that this run's change fixes; it resolves once the pull request with the fix is merged.",
        {"issue": str, "fix": str},
    )
    async def resolve_fixed(arguments: dict[str, Any]) -> dict[str, Any]:
        await bugsink.propose_fix(arguments["issue"], arguments["fix"])
        return answer("It resolves once the pull request with this fix is merged.")

    @tool(
        "resolve",
        "Resolve an issue that needs no code change: its cause is gone, already fixed on main, or intended. "
        "The reason is posted on the issue; it opens again on its own if it recurs.",
        {"issue": str, "reason": str},
    )
    async def resolve(arguments: dict[str, Any]) -> dict[str, Any]:
        await bugsink.settle(arguments["issue"], arguments["reason"])
        return answer("Resolved.")

    @tool("create_project", "Create a Bugsink project for a component and return its DSN.", {"name": str})
    async def create_project(arguments: dict[str, Any]) -> dict[str, Any]:
        return answer(await bugsink.create_project(arguments["name"]))

    tools = [projects, issues, stacktrace, resolve_fixed, resolve, create_project]
    return create_sdk_mcp_server(name=SERVER_NAME, tools=tools)
