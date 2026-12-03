import httpx
from ops_gate.approval import APPROVAL

from repo_steward.proposals import Proposal

PROPOSALS = "/maintainer/ops-proposals"
DECISIONS = "/maintainer/decisions"
TIMEOUT_SECONDS = 30.0


# the backend holds the approver's key: it signs only after the owner signed in to it, never on the steward's word
class Backend:
    def __init__(self, api: str, key: str) -> None:
        self.api = api
        self.headers = {"X-API-Key": key}

    def client(self) -> httpx.Client:
        return httpx.Client(base_url=self.api, headers=self.headers, timeout=TIMEOUT_SECONDS)

    def propose(self, proposal: Proposal) -> None:
        body = {"id": proposal.id, "host": proposal.host, "words": list(proposal.words)}
        with self.client() as backend:
            backend.post(PROPOSALS, json=body).raise_for_status()

    def approval(self, proposal: str) -> str:
        with self.client() as backend:
            signed = backend.get(f"{PROPOSALS}/{proposal}/approval").raise_for_status().json()
        return f"{APPROVAL}{signed['expiry']}.{signed['nonce']}.{signed['signature']}"


def decision_url(api: str, component: str) -> str:
    return f"{api}{DECISIONS}/{component}"
