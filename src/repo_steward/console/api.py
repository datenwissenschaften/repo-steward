import asyncio
import hmac
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict

from anyio import to_thread
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from repo_steward.console.producers import CARD, Producers, Upload, card_of

LONGEST_WAIT_SECONDS = 25
CHECK_SECONDS = 0.5
BEARER = "Bearer "
CARD_ID = re.compile(CARD)
WAITING_BODY = "A card from {title} waits for you"

Handler = Callable[[Request], Awaitable[Response]]
Notify = Callable[[str, str, str, str], None]


def keyed(key: str, handle: Handler) -> Handler:
    async def checked(request: Request) -> Response:
        sent = request.headers.get("authorization", "")
        if not sent.startswith(BEARER) or not hmac.compare_digest(sent.removeprefix(BEARER), key):
            return JSONResponse({"error": "a valid API key is required"}, status_code=401)
        return await handle(request)

    return checked


def producer_routes(producers: Producers, key: str, notify: Notify) -> list[Route]:
    async def put(request: Request) -> Response:
        card = request.path_params["card"]
        if not CARD_ID.fullmatch(card):
            return JSONResponse({"error": f"a card id matches {CARD}"}, status_code=422)
        try:
            upload = Upload.model_validate(await request.json())
            producers.put(card_of(card, upload))
        except (ValidationError, ValueError) as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        if upload.notify:
            await to_thread.run_sync(notify, card, upload.title, WAITING_BODY.format(title=upload.title), "/")
        return Response(status_code=204)

    async def remove(request: Request) -> Response:
        found = producers.remove(request.path_params["card"])
        return Response(status_code=204 if found else 404)

    async def waiting(request: Request) -> Response:
        wait = min(int(request.query_params["wait"]), LONGEST_WAIT_SECONDS)
        deadline = time.monotonic() + wait
        while not producers.actions and time.monotonic() < deadline:
            await asyncio.sleep(CHECK_SECONDS)
        return JSONResponse([asdict(taken) for taken in producers.actions])

    async def taken(request: Request) -> Response:
        return Response(status_code=204 if producers.taken(int(request.path_params["action"])) else 404)

    return [
        Route("/api/cards/{card:str}", keyed(key, put), methods=["PUT"]),
        Route("/api/cards/{card:str}", keyed(key, remove), methods=["DELETE"]),
        Route("/api/actions", keyed(key, waiting), methods=["GET"]),
        Route("/api/actions/{action:int}", keyed(key, taken), methods=["DELETE"]),
    ]
