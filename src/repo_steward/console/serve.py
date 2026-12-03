from functools import partial
from threading import Thread
from typing import Any

import httpx2
import uvicorn

from repo_steward.config import Console
from repo_steward.console.actions import Actions
from repo_steward.console.api import producer_routes
from repo_steward.console.auth import Auth, OAuth
from repo_steward.console.display import Display
from repo_steward.console.producers import Producers
from repo_steward.console.push import Pusher, public_key
from repo_steward.console.web import STATIC, Parts, console_app
from repo_steward.environment import (
    CONSOLE_KEY,
    DISCORD_CLIENT_ID,
    DISCORD_CLIENT_SECRET,
    SESSION_SECRET,
    VAPID_KEY,
    WORKSPACE,
    secret,
)
from repo_steward.loop import Loop

PORT = 8000
EVERY_INTERFACE = "0.0.0.0"


def serve(console: Console, display: Display, loop: Loop, actions: Actions, pusher: Pusher) -> None:
    def owner(name: str, context: dict[str, Any]) -> None:
        loop.call(partial(actions.handle, display, name, context))

    oauth = OAuth(secret(DISCORD_CLIENT_ID), secret(DISCORD_CLIENT_SECRET))
    auth = Auth(console, oauth, secret(SESSION_SECRET), httpx2.AsyncHTTPTransport())
    producers = Producers(WORKSPACE)
    parts = Parts(console, auth, display, producers, owner, pusher.add, public_key(secret(VAPID_KEY)))
    app = console_app(parts, producer_routes(producers, secret(CONSOLE_KEY), pusher.send), STATIC)
    settings = uvicorn.Config(
        app, host=EVERY_INTERFACE, port=PORT, proxy_headers=True, forwarded_allow_ips="*", access_log=False
    )
    Thread(target=uvicorn.Server(settings).run, daemon=True, name="console").start()
