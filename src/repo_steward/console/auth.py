import hmac
import secrets
from dataclasses import dataclass

import httpx2
from authlib.common.security import generate_token
from authlib.integrations.httpx_client import AsyncOAuth2Client
from itsdangerous import BadSignature, URLSafeTimedSerializer
from loguru import logger
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from repo_steward.config import Console

AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
EXCHANGE_URL = "https://discord.com/api/oauth2/token"
ME_URL = "https://discord.com/api/v10/users/@me"
CALLBACK = "/auth/discord"
SCOPE = "identify"
SESSION_COOKIE = "__Host-steward-session"
LOGIN_COOKIE = "__Host-steward-login"
SESSION_SECONDS = 30 * 24 * 3600
LOGIN_SECONDS = 600
VERIFIER_LENGTH = 64
CSRF_BYTES = 32
PAGE = '<!doctype html><meta charset="utf-8"><title>Steward</title><p>{text}</p>'
# the callback arrives from discord.com, where a strict cookie is not sent; a fresh same-site navigation carries it
SIGNED_IN = '<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/"><title>Steward</title>'
STRANGER = "Only the owner of this steward may sign in."
BROKEN = "The sign-in did not come back as it left. Start again at /login."


@dataclass(slots=True, frozen=True)
class OAuth:
    client_id: str
    client_secret: str


@dataclass(slots=True, frozen=True)
class Session:
    user: str
    csrf: str


def page(text: str, status: int) -> HTMLResponse:
    return HTMLResponse(PAGE.format(text=text), status_code=status)


class Auth:
    """Discord OAuth2 only proves who signs in; the session is the steward's own signed cookie."""

    def __init__(self, console: Console, oauth: OAuth, secret: str, transport: httpx2.AsyncBaseTransport) -> None:
        self.console = console
        self.oauth = oauth
        self.transport = transport
        self.sessions = URLSafeTimedSerializer(secret, salt="session")
        self.logins = URLSafeTimedSerializer(secret, salt="login")

    def discord(self) -> AsyncOAuth2Client:
        redirect = f"{self.console.url}{CALLBACK}"
        return AsyncOAuth2Client(
            client_id=self.oauth.client_id,
            client_secret=self.oauth.client_secret,
            scope=SCOPE,
            redirect_uri=redirect,
            code_challenge_method="S256",
            transport=self.transport,
        )

    async def login(self, request: Request) -> Response:
        verifier = generate_token(VERIFIER_LENGTH)
        async with self.discord() as discord:
            url, state = discord.create_authorization_url(AUTHORIZE_URL, code_verifier=verifier, prompt="none")
        response = RedirectResponse(url, status_code=302)
        signed = self.logins.dumps({"state": state, "verifier": verifier})
        response.set_cookie(LOGIN_COOKIE, signed, LOGIN_SECONDS, path="/", secure=True, httponly=True, samesite="lax")
        return response

    async def callback(self, request: Request) -> Response:
        login = self.started(request)
        if login is None or not hmac.compare_digest(request.query_params.get("state", ""), login["state"]):
            return page(BROKEN, 400)
        if "code" not in request.query_params:
            return page(STRANGER, 403)
        async with self.discord() as discord:
            await discord.fetch_token(EXCHANGE_URL, code=request.query_params["code"], code_verifier=login["verifier"])
            user = str((await discord.get(ME_URL)).raise_for_status().json()["id"])
        if not hmac.compare_digest(user, self.console.owner):
            logger.warning(f"Discord user {user} tried to sign in to the console and was refused")
            return page(STRANGER, 403)
        response = HTMLResponse(SIGNED_IN)
        response.delete_cookie(LOGIN_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        signed = self.sessions.dumps({"user": user, "csrf": secrets.token_urlsafe(CSRF_BYTES)})
        response.set_cookie(
            SESSION_COOKIE, signed, SESSION_SECONDS, path="/", secure=True, httponly=True, samesite="strict"
        )
        logger.info("The owner signed in to the console")
        return response

    def started(self, request: Request) -> dict[str, str] | None:
        try:
            found: dict[str, str] = self.logins.loads(request.cookies[LOGIN_COOKIE], max_age=LOGIN_SECONDS)
        except (KeyError, BadSignature):
            return None
        return found

    def session(self, request: Request) -> Session | None:
        try:
            found = self.sessions.loads(request.cookies[SESSION_COOKIE], max_age=SESSION_SECONDS)
        except (KeyError, BadSignature):
            return None
        return Session(found["user"], found["csrf"]) if hmac.compare_digest(found["user"], self.console.owner) else None

    def logout(self) -> Response:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response
