import base64
import json
import threading
from pathlib import Path

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from loguru import logger
from pydantic import BaseModel, ConfigDict, Field
from pywebpush import WebPushException, webpush

from repo_steward.state import loaded, saved

SUBSCRIPTIONS_FILE = "push.json"
# a phone that is off for a day misses the note, the console still shows it
TTL_SECONDS = 86400
# a slow push service must not hold the steward's loop
TIMEOUT_SECONDS = 10
GONE = (404, 410)
KEY_BYTES = 32
THREAD_PATH = "/#/thread/{tag}"


class Keys(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class Subscription(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    endpoint: str = Field(pattern=r"^https://")
    # the browser's PushSubscription names it so
    expirationTime: float | None
    keys: Keys


def unpadded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# the private key is the raw P-256 scalar in base64url, as `npx web-push generate-vapid-keys` prints it
def public_key(private: str) -> str:
    raw = unpadded(private)
    if len(raw) != KEY_BYTES:
        raise ValueError(f"VAPID_PRIVATE_KEY must be {KEY_BYTES} bytes in base64url, not {len(raw)}")
    key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())
    point = key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(point).decode().rstrip("=")


class Pusher:
    """Web Push to the owner's installed consoles, signed with the steward's VAPID key."""

    def __init__(self, folder: Path, key: str, contact: str) -> None:
        self.path = folder / SUBSCRIPTIONS_FILE
        self.key = key
        self.contact = contact
        self.lock = threading.Lock()
        self.subscriptions = loaded(
            self.path, lambda found: [Subscription(**kept) for kept in found], list[Subscription]()
        )

    def add(self, subscription: Subscription) -> None:
        with self.lock:
            kept = [known for known in self.subscriptions if known.endpoint != subscription.endpoint]
            self.subscriptions = [*kept, subscription]
            self.save()

    def __call__(self, tag: str, title: str, body: str) -> None:
        self.send(tag, title, body, THREAD_PATH.format(tag=tag))

    def send(self, tag: str, title: str, body: str, path: str) -> None:
        data = json.dumps({"tag": tag, "title": title, "body": body, "url": path})
        with self.lock:
            for subscription in list(self.subscriptions):
                self.deliver(subscription, data)

    def deliver(self, subscription: Subscription, data: str) -> None:
        claims: dict[str, str | int] = {"sub": self.contact}
        try:
            webpush(subscription.model_dump(), data, self.key, claims, ttl=TTL_SECONDS, timeout=TIMEOUT_SECONDS)
        except WebPushException as error:
            if error.response is not None and error.response.status_code in GONE:
                self.subscriptions.remove(subscription)
                self.save()
                logger.info("A push subscription expired, so it is dropped")
                return
            logger.warning(f"A push was not delivered: {error!r}")
        except requests.RequestException as error:
            logger.warning(f"A push was not delivered: {error!r}")

    def save(self) -> None:
        saved(self.path, json.dumps([subscription.model_dump() for subscription in self.subscriptions]))
