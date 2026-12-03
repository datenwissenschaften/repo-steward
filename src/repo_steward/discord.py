import json
from functools import cache
from typing import Any

import httpx

from repo_steward.environment import redacted
from repo_steward.interface.components import note

API_URL = "https://discord.com/api/v10"
TIMEOUT_SECONDS = 30.0
PAGE_SIZE = 100
GONE = (httpx.codes.NOT_FOUND,)
REFUSED = (httpx.codes.BAD_REQUEST,)
THREAD_EXISTS = 160004
ARCHIVE_MINUTES = 1440
LONGEST_THREAD_NAME = 100


def cleaned(body: dict[str, object]) -> dict[str, object]:
    shown: dict[str, object] = json.loads(redacted(json.dumps(body)))
    return shown


def client(token: str) -> httpx.Client:
    return httpx.Client(base_url=API_URL, headers={"Authorization": f"Bot {token}"}, timeout=TIMEOUT_SECONDS)


@cache
def bot_id(token: str) -> str:
    with client(token) as discord:
        return str(discord.get("/users/@me").raise_for_status().json()["id"])


class Channel:
    def __init__(self, token: str, channel: str) -> None:
        self.token = token
        self.id = channel
        self.messages = f"/channels/{channel}/messages"

    def read(self, params: dict[str, str | int]) -> list[dict[str, Any]]:
        with client(self.token) as discord:
            response = discord.get(self.messages, params={**params, "limit": PAGE_SIZE})
        if response.status_code in GONE:
            return []
        response.raise_for_status()
        return sorted(response.json(), key=lambda found: int(found["id"]))

    def after(self, message: str) -> list[dict[str, Any]]:
        return self.read({"after": message})

    def recent(self) -> list[dict[str, Any]]:
        return self.read({})

    def delete(self, message: str) -> None:
        with client(self.token) as discord:
            response = discord.delete(f"{self.messages}/{message}")
        if response.status_code not in GONE:
            response.raise_for_status()

    def inside(self, thread: str) -> "Channel":
        return Channel(self.token, thread)

    def thread(self, message: str, name: str) -> None:
        body = {"name": name[:LONGEST_THREAD_NAME], "auto_archive_duration": ARCHIVE_MINUTES}
        with client(self.token) as discord:
            response = discord.post(f"{self.messages}/{message}/threads", json=body)
        if response.status_code not in REFUSED or response.json()["code"] != THREAD_EXISTS:
            response.raise_for_status()

    def remove(self) -> None:
        with client(self.token) as discord:
            response = discord.delete(f"/channels/{self.id}")
        if response.status_code not in GONE:
            response.raise_for_status()

    def active_threads(self) -> dict[str, str | None]:
        with client(self.token) as discord:
            guild = discord.get(f"/channels/{self.id}").raise_for_status().json()["guild_id"]
            response = discord.get(f"/guilds/{guild}/threads/active")
            response.raise_for_status()
        threads = [thread for thread in response.json()["threads"] if thread["parent_id"] == self.id]
        return {thread["id"]: thread["last_message_id"] for thread in threads}

    def sent(self, body: dict[str, object]) -> httpx.Response:
        with client(self.token) as discord:
            return discord.post(self.messages, json={**cleaned(body), "allowed_mentions": {"parse": []}})

    def send(self, body: dict[str, object]) -> str:
        return str(self.sent(body).raise_for_status().json()["id"])

    def edit(self, message: str, body: dict[str, object]) -> None:
        with client(self.token) as discord:
            discord.patch(f"{self.messages}/{message}", json=cleaned(body)).raise_for_status()

    def reply(self, message: str, text: str) -> None:
        reference = {"message_id": message, "fail_if_not_exists": False}
        self.send({**note(text), "message_reference": reference})

    def post(self, text: str) -> None:
        response = self.sent(note(text))
        if response.status_code not in GONE:
            response.raise_for_status()
