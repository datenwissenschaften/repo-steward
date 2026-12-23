import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from repo_steward.config import Config
from repo_steward.digest import Digest
from repo_steward.discord import EPOCH_MS, TIME_SHIFT, Channel
from repo_steward.inbox import Inbox

OWNER = "1100000000000000002"
CHANNEL = "1100000000000000003"
GUILD = "1100000000000000004"
STRANGER = "1100000000000000005"


FAKES: dict[Channel, "FakeDiscord"] = {}


def fake_of(channel: Channel) -> "FakeDiscord":
    return FAKES[channel]


def snowflake(at: datetime) -> int:
    return (int(at.timestamp() * 1000) - EPOCH_MS) << TIME_SHIFT


def written(id: str, author: str, content: str) -> dict[str, Any]:
    return {"id": id, "type": 0, "author": {"id": author}, "content": content}


class FakeDiscord:
    """Discord's REST API as the steward uses it: what it posts is kept, what it reads is served."""

    def __init__(self) -> None:
        self.posted: list[tuple[str, dict[str, Any]]] = []
        self.threads: dict[str, str] = {}
        self.messages: dict[str, list[dict[str, Any]]] = {CHANNEL: []}
        self.next = 1200000000000000000
        # what the steward deleted, by its path under /channels; a path in gone was deleted by someone else
        self.deleted: list[str] = []
        self.gone: set[str] = set()
        self.pinned: set[str] = set()

    def channel(self, config: Config) -> Channel:
        channel = Channel("bot-token", config.discord, httpx.MockTransport(self.respond))
        FAKES[channel] = self
        return channel

    def inbox(self, folder: Path, config: Config, commands: Callable[[str], str | None]) -> Inbox:
        channel = self.channel(config)
        return Inbox(folder, commands, channel, Digest(folder, channel, config.discord))

    def said(self, channel: str) -> list[str]:
        return [body["content"] for posted, body in self.posted if posted == channel and "content" in body]

    def embeds(self, channel: str) -> list[dict[str, Any]]:
        return [embed for posted, body in self.posted if posted == channel for embed in body.get("embeds", [])]

    def respond(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bot bot-token"
        parts = request.url.path.removeprefix("/api/v10/").split("/")
        if request.method == "DELETE":
            path = "/".join(parts[1:])
            if path in self.gone:
                return httpx.Response(404, json={"message": "Unknown Message"})
            self.deleted.append(path)
            return httpx.Response(204)
        if request.method == "POST" and parts[-1] == "threads":
            self.threads[parts[3]] = json.loads(request.content)["name"]
            self.messages.setdefault(parts[3], [])
            return httpx.Response(201, json={"id": parts[3]})
        if request.method == "POST":
            self.next += 1
            self.posted.append((parts[1], json.loads(request.content)))
            return httpx.Response(200, json={"id": str(self.next)})
        if request.method == "GET" and len(parts) == 4 and parts[2] == "messages":
            if "/".join(parts[1:]) in self.gone:
                return httpx.Response(404, json={"message": "Unknown Message"})
            return httpx.Response(200, json={"id": parts[3], "pinned": parts[3] in self.pinned})
        if parts == ["channels", CHANNEL]:
            return httpx.Response(200, json={"id": CHANNEL, "guild_id": GUILD})
        if parts[0] == "guilds":
            active = [
                {"id": thread, "parent_id": CHANNEL, "last_message_id": found[-1]["id"] if found else None}
                for thread, found in self.messages.items()
                if thread != CHANNEL
            ]
            return httpx.Response(200, json={"threads": active})
        after = int(request.url.params["after"]) if "after" in request.url.params else 0
        return httpx.Response(200, json=[found for found in self.messages[parts[1]] if int(found["id"]) > after])
