from datetime import UTC, datetime
from functools import cached_property
from typing import Any

import httpx

from repo_steward.config import Discord
from repo_steward.environment import redacted

API_URL = "https://discord.com/api/v10"
TIMEOUT_SECONDS = 30.0
PAGE_SIZE = 100
LONGEST_MESSAGE = 2000
LONGEST_THREAD_NAME = 100
ARCHIVE_MINUTES = 10080
# a message the owner writes, or a reply to one; the thread starter and other system messages carry no request
WRITTEN = (0, 19)
SILENT: dict[str, list[str]] = {"parse": []}
# a message id is a snowflake: its high bits count the milliseconds since Discord's epoch, the start of 2015
EPOCH_MS = 1420070400000
TIME_SHIFT = 22


def posted_at(message: str) -> datetime:
    return datetime.fromtimestamp(((int(message) >> TIME_SHIFT) + EPOCH_MS) / 1000, UTC)


def fitted(text: str) -> str:
    shown = redacted(text).strip()
    return shown if len(shown) <= LONGEST_MESSAGE else f"{shown[: LONGEST_MESSAGE - 1]}…"


class Channel:
    """The owner's channel, through Discord's REST API with the bot's token; the steward needs no gateway."""

    def __init__(self, token: str, settings: Discord, transport: httpx.BaseTransport) -> None:
        self.id = settings.channel
        self.owner = settings.owner
        self.headers = {"Authorization": f"Bot {token}"}
        self.transport = transport

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=API_URL, headers=self.headers, timeout=TIMEOUT_SECONDS, transport=self.transport)

    def send(self, channel: str, body: dict[str, Any]) -> str:
        with self.client() as discord:
            return str(discord.post(f"/channels/{channel}/messages", json=body).raise_for_status().json()["id"])

    def post(self, text: str) -> str:
        return self.send(self.id, {"content": fitted(text), "allowed_mentions": SILENT})

    def show(self, embed: dict[str, Any]) -> str:
        return self.send(self.id, {"embeds": [embed], "allowed_mentions": SILENT})

    def say(self, thread: str, text: str) -> None:
        self.send(thread, {"content": fitted(text), "allowed_mentions": SILENT})

    def reply(self, message: str, text: str) -> str:
        reference = {"message_id": message, "fail_if_not_exists": False}
        return self.send(self.id, {"content": fitted(text), "allowed_mentions": SILENT, "message_reference": reference})

    # the only message that mentions the owner
    def mention(self, text: str) -> str:
        body = {"content": fitted(f"<@{self.owner}> {text}"), "allowed_mentions": {"users": [self.owner]}}
        return self.send(self.id, body)

    # the steward deletes only its own messages; one already gone is fine
    # a message someone pinned stays: the owner keeps it on purpose; True when it is gone
    def delete(self, message: str) -> bool:
        path = f"/channels/{self.id}/messages/{message}"
        with self.client() as discord:
            found = discord.get(path)
        if found.status_code == httpx.codes.NOT_FOUND:
            return True
        if found.raise_for_status().json()["pinned"]:
            return False
        self.removed(path)
        return True

    # deleting a thread takes the messages in it, not the message it started on
    def delete_thread(self, thread: str) -> None:
        self.removed(f"/channels/{thread}")

    def removed(self, path: str) -> None:
        with self.client() as discord:
            response = discord.delete(path)
        if response.status_code != httpx.codes.NOT_FOUND:
            response.raise_for_status()

    # a thread started on a message has the message's id
    def thread(self, message: str, name: str) -> str:
        body = {"name": name.strip()[:LONGEST_THREAD_NAME] or message, "auto_archive_duration": ARCHIVE_MINUTES}
        with self.client() as discord:
            discord.post(f"/channels/{self.id}/messages/{message}/threads", json=body).raise_for_status()
        return message

    def messages(self, channel: str, after: str | None) -> list[dict[str, Any]]:
        params: dict[str, str | int] = {"limit": PAGE_SIZE} if after is None else {"limit": PAGE_SIZE, "after": after}
        with self.client() as discord:
            found = discord.get(f"/channels/{channel}/messages", params=params).raise_for_status().json()
        return sorted(found, key=lambda message: int(message["id"]))

    @cached_property
    def guild(self) -> str:
        with self.client() as discord:
            return str(discord.get(f"/channels/{self.id}").raise_for_status().json()["guild_id"])

    def active_threads(self) -> dict[str, str | None]:
        with self.client() as discord:
            threads = discord.get(f"/guilds/{self.guild}/threads/active").raise_for_status().json()["threads"]
        return {thread["id"]: thread["last_message_id"] for thread in threads if thread["parent_id"] == self.id}

    def from_owner(self, message: dict[str, Any]) -> bool:
        return message["type"] in WRITTEN and message["author"]["id"] == self.owner
