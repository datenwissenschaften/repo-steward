from dataclasses import dataclass

import httpx
from loguru import logger
from ops_gate.approval import APPROVAL

from repo_steward.discord import API_URL
from repo_steward.proposals import Proposal

ACTIONS = "/maintainer/actions"
PROPOSALS = "/maintainer/ops-proposals"
TIMEOUT_SECONDS = 30.0
EPHEMERAL = 1 << 6


@dataclass(slots=True, frozen=True)
class Click:
    id: int
    surface: str
    component: str
    application: str
    token: str


class DiscordClicks:
    def __init__(self, api: str, key: str) -> None:
        self.api = api
        self.headers = {"X-API-Key": key}

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.api, headers=self.headers, timeout=TIMEOUT_SECONDS)

    def waiting(self, seconds: int) -> list[Click]:
        with self.client() as backend:
            response = backend.get(ACTIONS, params={"wait": seconds})
            response.raise_for_status()
        return [
            Click(click["id"], click["surface"], click["component"], click["application"], click["token"])
            for click in response.json()
        ]

    def taken(self, action: int) -> None:
        with self.client() as backend:
            backend.delete(f"{ACTIONS}/{action}").raise_for_status()

    def reply(self, click: Click, text: str) -> None:
        body: dict[str, object] = {"content": text, "flags": EPHEMERAL, "allowed_mentions": {"parse": []}}
        try:
            with httpx.Client(base_url=API_URL, timeout=TIMEOUT_SECONDS) as discord:
                response = discord.post(f"/webhooks/{click.application}/{click.token}", json=body)
        except httpx.TransportError as error:
            logger.warning(f"The reply to {click.component} on {click.surface} was not sent: {type(error).__name__}")
            return
        if response.is_error:
            logger.warning(f"The reply to {click.component} on {click.surface} was not shown: {response.status_code}")

    def propose(self, proposal: Proposal) -> None:
        body = {"id": proposal.id, "host": proposal.host, "words": list(proposal.words)}
        with self.client() as backend:
            backend.post(PROPOSALS, json=body).raise_for_status()

    def approval(self, proposal: str) -> str:
        with self.client() as backend:
            signed = backend.get(f"{PROPOSALS}/{proposal}/approval").raise_for_status().json()
        return f"{APPROVAL}{signed['expiry']}.{signed['nonce']}.{signed['signature']}"
