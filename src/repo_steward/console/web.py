import hmac
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from a2ui.core.schema.v1_0.renderer_to_agent import A2uiRendererActionMessage
from pydantic import ValidationError
from sse_starlette import EventSourceResponse
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from repo_steward.config import Console, Theme
from repo_steward.console.auth import Auth, Session
from repo_steward.console.display import Display
from repo_steward.console.producers import Producers
from repo_steward.console.push import Subscription
from repo_steward.console.stream import events

Owner = Callable[[str, dict[str, Any]], None]
Handler = Callable[[Request], Awaitable[Response]]
CSRF_HEADER = "x-csrf-token"
PRODUCER_PREFIX = "producer-"
STATIC = Path(__file__).with_name("static")
# a strict policy: the page runs only its own bundled script and talks only to the steward
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; form-action 'self'; frame-ancestors 'none'; "
    "base-uri 'none'"
)
HEADERS = [
    (b"content-security-policy", POLICY.encode()),
    (b"strict-transport-security", b"max-age=63072000; includeSubDomains"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
]


FONT_PATH = "/theme/heading.woff2"
FONT_FACE = '@font-face {{ font-family: "steward-heading"; src: url("{path}") format("woff2"); font-display: swap; }}\n'
HEADING_FONT = '"steward-heading", ui-monospace, monospace'
SCANLINES = {True: "block", False: "none"}


# the configured look overrides the console's neutral defaults, which its stylesheet defines
def theme_css(theme: Theme | None) -> str:
    if theme is None:
        return ""
    hooks = {
        "accent": theme.accent,
        "on-accent": theme.on_accent,
        "background": theme.background,
        "surface": theme.surface,
        "text": theme.text,
        "scanlines": SCANLINES[theme.scanlines],
    }
    if theme.heading_font is not None:
        hooks["heading-font"] = HEADING_FONT
    shown = " ".join(f"--steward-{name}: {value};" for name, value in hooks.items())
    face = "" if theme.heading_font is None else FONT_FACE.format(path=FONT_PATH)
    return f"{face}:root:root {{ color-scheme: {theme.scheme}; {shown} }}\n"


@dataclass(slots=True, frozen=True)
class Parts:
    console: Console
    auth: Auth
    display: Display
    producers: Producers
    owner: Owner
    push: Callable[[Subscription], None]
    vapid: str


def secured(app: ASGIApp) -> ASGIApp:
    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        async def headed(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], *HEADERS]
            await send(message)

        await app(scope, receive, headed)

    return wrapped


def signed_in(parts: Parts, handle: Callable[[Request, Session], Awaitable[Response]]) -> Handler:
    async def checked(request: Request) -> Response:
        session = parts.auth.session(request)
        if session is None:
            return JSONResponse({"error": "sign in at /login"}, status_code=401)
        if request.method == "POST" and not same_origin(parts.console, request, session):
            return JSONResponse({"error": "cross-site or missing CSRF token"}, status_code=403)
        return await handle(request, session)

    return checked


def same_origin(console: Console, request: Request, session: Session) -> bool:
    token = request.headers.get(CSRF_HEADER, "")
    return request.headers.get("origin") == console.url and hmac.compare_digest(token, session.csrf)


def owner_routes(parts: Parts) -> list[Route]:
    async def home(request: Request) -> Response:
        if parts.auth.session(request) is None:
            return RedirectResponse("/login", status_code=302)
        return FileResponse(STATIC / "index.html")

    async def session(request: Request, owner: Session) -> Response:
        return JSONResponse({"csrf": owner.csrf, "vapid": parts.vapid})

    async def stream(request: Request, owner: Session) -> Response:
        thread = request.path_params.get("thread")
        return EventSourceResponse(events(parts.display, parts.producers, thread))

    async def action(request: Request, owner: Session) -> Response:
        try:
            sent = A2uiRendererActionMessage.model_validate(await request.json()).action
        except (ValidationError, ValueError) as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        card = sent.surface_id.removeprefix(PRODUCER_PREFIX)
        if sent.surface_id.startswith(PRODUCER_PREFIX) and card in parts.producers.cards:
            parts.producers.act(card, sent.model_dump(mode="json", by_alias=True, exclude_none=True))
        else:
            parts.owner(sent.name, sent.context)
        return Response(status_code=202)

    async def decided(request: Request, owner: Session) -> Response:
        parts.owner("decided", {"component": str((await request.json())["component"])})
        return Response(status_code=202)

    async def subscribe(request: Request, owner: Session) -> Response:
        try:
            parts.push(Subscription.model_validate(await request.json()))
        except (ValidationError, ValueError) as error:
            return JSONResponse({"error": str(error)}, status_code=422)
        return Response(status_code=201)

    async def logout(request: Request, owner: Session) -> Response:
        return parts.auth.logout()

    async def theme(request: Request) -> Response:
        return PlainTextResponse(theme_css(parts.console.theme), media_type="text/css")

    async def font(request: Request) -> Response:
        theme = parts.console.theme
        if theme is None or theme.heading_font is None:
            return Response(status_code=404)
        return FileResponse(theme.heading_font, media_type="font/woff2")

    return [
        Route("/", home),
        Route("/login", parts.auth.login),
        Route("/theme.css", theme),
        Route(FONT_PATH, font),
        Route("/auth/discord", parts.auth.callback),
        Route("/session", signed_in(parts, session)),
        Route("/stream", signed_in(parts, stream)),
        Route("/stream/{thread:str}", signed_in(parts, stream)),
        Route("/actions", signed_in(parts, action), methods=["POST"]),
        Route("/decisions", signed_in(parts, decided), methods=["POST"]),
        Route("/push", signed_in(parts, subscribe), methods=["POST"]),
        Route("/logout", signed_in(parts, logout), methods=["POST"]),
    ]


def console_app(parts: Parts, producer_routes: list[Route], static: Path) -> ASGIApp:
    routes = [*owner_routes(parts), *producer_routes, Mount("/", StaticFiles(directory=static))]
    return secured(Starlette(routes=routes))
