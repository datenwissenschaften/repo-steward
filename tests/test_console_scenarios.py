import base64
import json
import secrets
import threading
from datetime import timedelta
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import httpx
import httpx2
import pytest
from ops_gate.approval import APPROVAL
from ops_gate.table import load_table
from pytest_bdd import given, parsers, scenarios, then, when
from starlette.testclient import TestClient

from repo_steward import approvals
from repo_steward.backend import Backend, decision_url
from repo_steward.config import Console, FormShortcut, ReportShortcut, Theme
from repo_steward.console import push
from repo_steward.console.actions import Actions
from repo_steward.console.api import producer_routes
from repo_steward.console.auth import EXCHANGE_URL, ME_URL, Auth, OAuth
from repo_steward.console.display import NEEDS, SERVICE, Display, Entry
from repo_steward.console.lifecycle import WORKING_NOTE
from repo_steward.console.producers import Producers
from repo_steward.console.push import Pusher, public_key
from repo_steward.console.shortcuts import FILL_IN, Shortcuts
from repo_steward.console.stream import view
from repo_steward.console.web import CSRF_HEADER, Parts, console_app
from repo_steward.console.workbench import Workbench
from repo_steward.enablings import Enablings
from repo_steward.followups import Outcome
from repo_steward.inbox import Inbox
from repo_steward.interviews import Interviews
from repo_steward.loop import Loop
from repo_steward.ops import Ops
from repo_steward.proposals import Proposal, Proposals
from repo_steward.sessions import Sessions
from tests.conftest import EXAMPLE, TABLE, run_now
from tests.test_ops import FakeSsh

scenarios("console.feature")

URL = "https://steward.example.com"
BACKEND = "https://api.example.com"
OWNER = "1100000000000000002"
STRANGER = "1100000000000000009"
API_KEY = "producer-key"
SUBSCRIPTION = {
    "endpoint": "https://push.example.com/send/a1",
    "expirationTime": None,
    "keys": {"p256dh": "BPhone", "auth": "secret"},
}
RETIRE = Proposal("0a1b2c3d", "", "main", ("retire",), "47 retired containers hold 9 GB")
SIGNED = {"expiry": 1767225600, "nonce": "n1", "signature": "s1"}
ARTICLE = {
    "title": "New article: The HUD clock",
    "notify": True,
    "components": [
        {"id": "root", "component": "Card", "child": "body"},
        {"id": "body", "component": "Column", "children": ["headline", "publish"]},
        {"id": "headline", "component": "Text", "text": "**The HUD clock** is ready to publish."},
        {
            "id": "publish",
            "component": "Button",
            "child": "publish_label",
            "variant": "primary",
            "action": {"event": {"name": "publish", "context": {"article": "12"}}},
        },
        {"id": "publish_label", "component": "Text", "text": "Publish"},
    ],
    "data": {},
}
NEW_TEST = FormShortcut.model_validate(
    {
        "kind": "form",
        "label": "New A/B test",
        "fields": [
            {"kind": "long_text", "name": "what", "label": "What to test"},
            {"kind": "text", "name": "a", "label": "Variant A"},
            {"kind": "text", "name": "b", "label": "Variant B"},
            {"kind": "choice", "name": "goal", "label": "The goal", "options": ["click", "play"]},
        ],
        "request": "Add the A/B test {what}: {a} against {b}, judged by {goal}.",
    }
)
NUMBERS_URL = "https://api.example.com/lakehouse/daily-numbers"
NUMBERS = ReportShortcut(kind="report", label="Yesterday's numbers", url=NUMBERS_URL, key_env="NUMBERS_KEY")
SHORTCUTS = (NEW_TEST, NUMBERS)
ZONE = ZoneInfo("Africa/Johannesburg")
FONT = EXAMPLE.parent / "fonts" / "Silkscreen-Regular.woff2"


def metric(
    label: str, values: tuple[float | None, float | None, float | None], direction: str, good_when: str, unit: str
) -> dict[str, Any]:
    yesterday, rolling, change = values
    return {
        "label": label,
        "yesterday": yesterday,
        "rolling_7d": rolling,
        "change_percent": change,
        "direction": direction,
        "good_when": good_when,
        "unit": unit,
    }


DAILY = {
    "day": "2026-12-03",
    "groups": [
        {
            "name": "Audience",
            "items": [metric("Twitch average viewers", (12.0, 10.5, 20.0), "up", "up", "")],
        },
        {
            "name": "The AI",
            "items": [
                metric("Lab spend", (6.5, 5.0, 30.0), "up", "down", "USD"),
                metric("Call-to-action click rate", (3.1, 3.05, 2.0), "flat", "up", "%"),
                metric("Records broken", (2.0, 0.29, None), "up", "up", ""),
                metric("Downtime of the worst monitor", (None, 4.0, None), "flat", "down", "min"),
            ],
        },
    ],
}
AB_TESTS = {
    "day": None,
    "groups": [
        {
            "name": "cta_copy · visit · running",
            "columns": ["Variant", "Visitors", "Goal rate", "Lift"],
            "rows": [["watch_live", 1204, "3.1%", None], ["beat_the_ai", 1190, "3.6%", "+16%"]],
        }
    ],
}


def numbers_service(world: dict[str, Any]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        world["fetched"].append((str(request.url), request.headers["authorization"]))
        if world["report"] is None:
            raise httpx.ConnectError("the backend restarts")
        return httpx.Response(200, json=world["report"])

    return httpx.MockTransport(answer)


def discord(user: str) -> httpx2.MockTransport:
    def answer(request: httpx2.Request) -> httpx2.Response:
        if str(request.url) == EXCHANGE_URL:
            assert b"code_verifier=" in request.content
            return httpx2.Response(200, json={"access_token": "discord-token", "token_type": "Bearer"})
        assert str(request.url) == ME_URL and request.headers["authorization"] == "Bearer discord-token"
        return httpx2.Response(200, json={"id": user})

    return httpx2.MockTransport(answer)


def signed_backend(asked: list[str], headers: dict[str, str]) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(f"{request.method} {request.url.path} {request.headers['x-api-key']}")
        return httpx.Response(200, json=SIGNED)

    return httpx.Client(base_url=BACKEND, headers=headers, transport=httpx.MockTransport(answer))


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    pushes: list[dict[str, Any]] = []

    def webpush(subscription: dict[str, Any], data: str, key: str, claims: dict[str, str], **sent: Any) -> None:
        pushes.append({"to": subscription["endpoint"], "data": json.loads(data), "key": key, "claims": claims})

    monkeypatch.setattr(push, "webpush", webpush)
    vapid = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    console = Console(url=URL, owner=OWNER, theme=None, time_zone=ZONE, shortcuts=SHORTCUTS)
    loop, display, pusher = Loop(), Display(), Pusher(tmp_path, vapid, URL)
    inbox = Inbox(tmp_path, lambda text: None, pusher)
    sessions = Sessions(inbox, lambda request: Outcome((), (), "done"), lambda: False, lambda thread: None)
    proposals = Proposals(tmp_path / "proposals")
    ssh, asked = FakeSsh(0, "retired"), list[str]()
    backend = Backend(BACKEND, "backend-key")
    monkeypatch.setattr(backend, "client", partial(signed_backend, asked, backend.headers))
    approve = partial(
        approvals.approve,
        proposals,
        Enablings(tmp_path, ssh.ops(), lambda thread, text: None),
        backend,
        lambda thread: Ops(load_table(TABLE), ssh, partial(inbox.threads.note, thread)),
    )
    monkeypatch.setenv("NUMBERS_KEY", "numbers-key")
    found: dict[str, Any] = {"fetched": [], "report": None}
    shortcuts = Shortcuts(SHORTCUTS, numbers_service(found))
    interviews = Interviews(run_now, inbox.threads, timedelta(minutes=20))
    workbench = Workbench(inbox, sessions, None, proposals, display, ("token", BACKEND), shortcuts, ZONE, interviews)
    actions = Actions(workbench, proposals, (approve, partial(approvals.deny, proposals, inbox.threads)))
    workbench.poll()
    found.update(
        {
            "tmp_path": tmp_path,
            "console": console,
            "loop": loop,
            "display": display,
            "inbox": inbox,
            "sessions": sessions,
            "proposals": proposals,
            "workbench": workbench,
            "actions": actions,
            "pusher": pusher,
            "pushes": pushes,
            "ssh": ssh,
            "asked": asked,
            "vapid": vapid,
            "producers": Producers(tmp_path),
            "user": OWNER,
        }
    )
    return found


def client(world: dict[str, Any]) -> TestClient:
    static = world["tmp_path"] / "static"
    static.mkdir(exist_ok=True)
    (static / "index.html").write_text("<!doctype html><title>Steward</title>", encoding="utf-8")
    display, loop, actions = world["display"], world["loop"], world["actions"]

    def owner(name: str, context: dict[str, Any]) -> None:
        loop.call(partial(actions.handle, display, name, context))

    auth = Auth(world["console"], OAuth("client", "client-secret"), "session-secret", discord(world["user"]))
    parts = Parts(
        world["console"],
        auth,
        display,
        world["producers"],
        owner,
        world["pusher"].add,
        public_key(world["vapid"]),
    )
    app = console_app(parts, producer_routes(world["producers"], API_KEY, world["pusher"].send), static)
    return TestClient(app, base_url=URL)


def signed_in_as(world: dict[str, Any], user: str) -> httpx.Response:
    world["user"] = user
    world["client"] = client(world)
    started = world["client"].get("/login", follow_redirects=False)
    sent = parse_qs(urlparse(started.headers["location"]).query)
    assert sent["code_challenge_method"] == ["S256"] and sent["scope"] == ["identify"]
    returned: httpx.Response = world["client"].get(f"/auth/discord?code=c1&state={sent['state'][0]}")
    return returned


def owner_post(world: dict[str, Any], path: str, body: dict[str, Any]) -> httpx.Response:
    headers = {"origin": URL, CSRF_HEADER: world["csrf"]}
    sent: httpx.Response = world["client"].post(path, json=body, headers=headers)
    world["loop"].react(0)
    return sent


def action(name: str, surface: str, context: dict[str, Any]) -> dict[str, Any]:
    shown = {"name": name, "surfaceId": surface, "sourceComponentId": name, "timestamp": "2026-12-03T10:00:00Z"}
    return {"version": "1.0", "action": {**shown, "context": context}}


@given("the steward's console")
def steward_console(world: dict[str, Any]) -> None:
    world["client"] = client(world)


@given("the owner signed in to the console")
def owner_signed_in(world: dict[str, Any]) -> None:
    assert signed_in_as(world, OWNER).status_code == 200
    world["csrf"] = world["client"].get("/session").json()["csrf"]


@given("a session proposed retire on main")
def proposed(world: dict[str, Any]) -> None:
    world["inbox"].ask("Free some disk on main")
    world["thread"] = world["inbox"].state.pending[-1].thread
    world["proposals"].add(Proposal(RETIRE.id, world["thread"], RETIRE.host, RETIRE.words, RETIRE.reason))
    world["workbench"].poll()


@given("the owner's phone subscribed to pushes")
def subscribed(world: dict[str, Any]) -> None:
    assert owner_post(world, "/push", SUBSCRIPTION).status_code == 201


@when("the owner signs in with Discord")
def owner_signs_in(world: dict[str, Any]) -> None:
    world["response"] = signed_in_as(world, OWNER)


@when("a stranger signs in with Discord")
def stranger_signs_in(world: dict[str, Any]) -> None:
    world["response"] = signed_in_as(world, STRANGER)


@when(parsers.parse('the owner sends "{text}" from the console'))
def owner_sends(world: dict[str, Any], text: str) -> None:
    assert owner_post(world, "/actions", action("ask", "compose", {"text": text})).status_code == 202


@when("another site sends an action with the owner's cookie")
def cross_site(world: dict[str, Any]) -> None:
    sent = action("ask", "compose", {"text": "Delete the repository"})
    world["response"] = world["client"].post("/actions", json=sent, headers={"origin": "https://evil.example.com"})
    world["loop"].react(0)


@when("the backend sends the owner back with the approval")
def sent_back(world: dict[str, Any]) -> None:
    assert owner_post(world, "/decisions", {"component": f"approve_{RETIRE.id}"}).status_code == 202
    for running in [thread for thread in threading.enumerate() if thread.name.startswith(approvals.APPROVING)]:
        running.join()


@when(parsers.parse('a session answers a thread with "{text}"'))
def answered(world: dict[str, Any], text: str) -> None:
    world["inbox"].ask("Make room on the disk")
    world["thread"] = world["inbox"].state.pending[-1].thread
    world["inbox"].threads.note(world["thread"], text)


@when("the article pipeline puts a card with its API key")
def put_card(world: dict[str, Any]) -> None:
    sent = world["client"].put("/api/cards/article-12", json=ARTICLE, headers={"authorization": f"Bearer {API_KEY}"})
    assert sent.status_code == 204


@when("the owner presses the card's Publish")
def publish(world: dict[str, Any]) -> None:
    assert owner_post(world, "/actions", action("publish", "producer-article-12", {"article": "12"})).status_code == 202


@when("a card is put without the API key")
def put_without_key(world: dict[str, Any]) -> None:
    world["response"] = world["client"].put(
        "/api/cards/article-12", json=ARTICLE, headers={"authorization": "Bearer x"}
    )


@then("the console has a session for the owner")
def has_session(world: dict[str, Any]) -> None:
    assert world["response"].status_code == 200
    shown = world["client"].get("/session")
    assert shown.status_code == 200 and shown.json()["vapid"] == public_key(world["vapid"])
    assert world["client"].get("/").status_code == 200


@then("the console refuses them with 403")
def refused_stranger(world: dict[str, Any]) -> None:
    assert world["response"].status_code == 403


@then("the stranger has no session")
def no_session(world: dict[str, Any]) -> None:
    assert world["client"].get("/session").status_code == 401
    assert world["client"].get("/", follow_redirects=False).headers["location"] == "/login"


@then("a session works on it in a new thread")
def session_works(world: dict[str, Any]) -> None:
    [thread] = world["inbox"].threads.known
    assert world["inbox"].threads.known[thread].text == "Make the HUD clock bigger"
    assert world["sessions"].working_on(thread)
    world["thread"] = thread


@then("its card says the steward is working on it")
def card_working(world: dict[str, Any]) -> None:
    [card] = [surface for surface in world["display"].screen.board.surfaces if surface.id == f"item-{world['thread']}"]
    assert {"id": "headline", "component": "Text", "text": WORKING_NOTE, "variant": "body"} in card.components


@then("the console refuses it with 403 and nothing is queued")
def refused_action(world: dict[str, Any]) -> None:
    assert world["response"].status_code == 403
    assert world["inbox"].state.pending == [] and world["inbox"].threads.known == {}


@then("the card's Approve opens the backend's decision on that proposal")
def approve_opens(world: dict[str, Any]) -> None:
    [card] = [surface for surface in world["display"].screen.board.surfaces if surface.id == f"item-{world['thread']}"]
    [approve] = [component for component in card.components if component["id"] == "approve_0"]
    url = decision_url(BACKEND, f"approve_{RETIRE.id}")
    assert approve["action"] == {"functionCall": {"@call": "openUrl", "args": {"url": url}}}


@then("the steward runs the step once with the backend's signature")
def ran_signed(world: dict[str, Any]) -> None:
    assert world["asked"] == [f"GET /maintainer/ops-proposals/{RETIRE.id}/approval backend-key"]
    signature = f"{APPROVAL}{SIGNED['expiry']}.{SIGNED['nonce']}.{SIGNED['signature']}"
    assert world["ssh"].commands == [["ssh", "-F", "/ops/ssh_config", "main", f"retire {signature}"]]
    assert world["proposals"].all() == []


@then("the phone gets a push that opens that thread")
def pushed_thread(world: dict[str, Any]) -> None:
    thread = world["thread"]
    [sent] = world["pushes"]
    assert sent["to"] == SUBSCRIPTION["endpoint"] and sent["key"] == world["vapid"]
    assert sent["claims"] == {"sub": URL}
    assert sent["data"] == {
        "tag": thread,
        "title": "Make room on the disk",
        "body": "✅ The disk has room again.",
        "url": f"/#/thread/{thread}",
    }


@then("the console shows the card and the phone gets a push")
def card_shown(world: dict[str, Any]) -> None:
    shown = view(world["display"].screen, world["producers"], None)
    [card] = [surface for surface in shown.surfaces if surface.id == "producer-article-12"]
    assert card.components[0]["id"] == "root" and Entry(card.id, NEEDS, SERVICE) in shown.entries
    [sent] = world["pushes"]
    assert sent["data"]["title"] == ARTICLE["title"] and sent["data"]["url"] == "/"


@then("the article pipeline takes the owner's action once")
def taken(world: dict[str, Any]) -> None:
    headers = {"authorization": f"Bearer {API_KEY}"}
    [found] = world["client"].get("/api/actions?wait=0", headers=headers).json()
    assert (found["card"], found["action"]["name"], found["action"]["context"]) == (
        "article-12",
        "publish",
        {"article": "12"},
    )
    assert world["client"].delete(f"/api/actions/{found['id']}", headers=headers).status_code == 204
    assert world["client"].get("/api/actions?wait=0", headers=headers).json() == []
    assert world["inbox"].threads.known == {}


@then("the console refuses it with 401")
def refused_key(world: dict[str, Any]) -> None:
    assert world["response"].status_code == 401
    assert world["producers"].cards == {}


def board_surface(world: dict[str, Any], surface: str) -> list[dict[str, Any]]:
    [found] = [shown for shown in world["display"].screen.board.surfaces if shown.id == surface]
    return list(found.components)


def shown_text(world: dict[str, Any], surface: str) -> str:
    return "\n".join(part["text"] for part in board_surface(world, surface) if part["component"] == "Text")


def shortcut_of(label: str) -> int:
    return [shortcut.label for shortcut in SHORTCUTS].index(label)


@given("the numbers service answers with its report")
def daily_report(world: dict[str, Any]) -> None:
    world["report"] = DAILY


@given("the numbers service answers with a table of running tests")
def table_report(world: dict[str, Any]) -> None:
    world["report"] = AB_TESTS


@given("the numbers service is down")
def service_down(world: dict[str, Any]) -> None:
    world["report"] = None


@when(parsers.parse('the owner presses the shortcut "{label}"'))
def press_shortcut(world: dict[str, Any], label: str) -> None:
    sent = action("shortcut", "compose", {"shortcut": shortcut_of(label)})
    assert owner_post(world, "/actions", sent).status_code == 202


@when(
    parsers.re(r'the owner sends the form with "(?P<what>[^"]*)", "(?P<a>[^"]*)", "(?P<b>[^"]*)" and "(?P<goal>[^"]*)"')
)
def send_form(world: dict[str, Any], what: str, a: str, b: str, goal: str) -> None:
    filled = {"shortcut": shortcut_of(NEW_TEST.label), "what": what, "a": a, "b": b, "goal": [goal]}
    assert owner_post(world, "/actions", action("shortcut_send", "compose", filled)).status_code == 202


@then("the New request card shows the form's fields")
def form_shown(world: dict[str, Any]) -> None:
    kinds = {part["id"]: part["component"] for part in board_surface(world, "compose")}
    assert [kinds[f"form_{name}"] for name in ("what", "a", "b", "goal")] == ["TextField"] * 3 + ["ChoicePicker"]


@then("a session works on the filled-in request in a new thread")
def filled_request(world: dict[str, Any]) -> None:
    [thread] = world["inbox"].threads.known
    asked = world["inbox"].threads.known[thread].text
    assert asked == "Add the A/B test Hero headline: Watch live against Beat the AI, judged by click."
    assert world["sessions"].working_on(thread)


@then("the form closes")
def form_closed(world: dict[str, Any]) -> None:
    assert not any(part["id"].startswith("form_") for part in board_surface(world, "compose"))


@then("the console asks for every field and nothing is queued")
def not_sent(world: dict[str, Any]) -> None:
    assert world["display"].screen.notice[1] == FILL_IN
    assert world["inbox"].state.pending == [] and world["inbox"].threads.known == {}


@then("a card shows each number with its 7-day average and its change")
def numbers_card(world: dict[str, Any]) -> None:
    shown = shown_text(world, "report-1")
    assert "**Yesterday's numbers · 2026-12-03**" in shown and "**Audience**" in shown
    assert "Twitch average viewers: **12** · 7-day 10.5 · 🟢 ▲ +20%" in shown


@then("a good move is green, a bad move is red and a flat one is grey")
def coloured(world: dict[str, Any]) -> None:
    shown = shown_text(world, "report-1")
    assert "Lab spend: **6.5 USD** · 7-day 5 USD · 🔴 ▲ +30%" in shown
    assert "Call-to-action click rate: **3.1%** · 7-day 3.05% · ⚪ ▬ +2%" in shown


@then("a missing value shows as a dash and a rise from zero shows its arrow without a percentage")
def dashes(world: dict[str, Any]) -> None:
    shown = [line.rstrip() for line in shown_text(world, "report-1").splitlines()]
    assert "Records broken: **2** · 7-day 0.29 · 🟢 ▲" in shown
    assert "Downtime of the worst monitor: **\u2013** · 7-day 4 min · ⚪ ▬" in shown


@then("the numbers service was asked with its bearer key")
def asked_with_key(world: dict[str, Any]) -> None:
    assert world["fetched"] == [(NUMBERS_URL, "Bearer numbers-key")]


@then("the card shows each row with its column names")
def table_card(world: dict[str, Any]) -> None:
    shown = shown_text(world, "report-1")
    assert "**cta_copy · visit · running**" in shown
    assert "**watch_live** · Visitors 1,204 · Goal rate 3.1% · Lift \u2013" in shown
    assert "**beat_the_ai** · Visitors 1,190 · Goal rate 3.6% · Lift +16%" in shown


@then("its card says the report could not be loaded and why")
def failed_card(world: dict[str, Any]) -> None:
    assert "⚠️ Yesterday's numbers could not be loaded: the backend restarts" in shown_text(world, "report-1")


@given("the owner's console has RetroSpeedLab's theme")
def themed(world: dict[str, Any]) -> None:
    theme = Theme(
        scheme="dark",
        accent="#e6b85c",
        on_accent="#120f12",
        background="#120f12",
        surface="#1d171c",
        text="#fff8e8",
        heading_font=FONT,
        scanlines=True,
    )
    world["console"] = world["console"].model_copy(update={"theme": theme})
    world["client"] = client(world)


@when("the page loads its theme")
def loads_theme(world: dict[str, Any]) -> None:
    world["response"] = world["client"].get("/theme.css")


@then("the theme names the heading font the steward serves and turns the scanlines on")
def theme_font(world: dict[str, Any]) -> None:
    css = world["response"].text
    assert '@font-face { font-family: "steward-heading"; src: url("/theme/heading.woff2") format("woff2");' in css
    assert "--steward-scanlines: block;" in css
    assert "font-src 'self'" in world["response"].headers["content-security-policy"]


@then("the font comes from the steward itself as woff2")
def font_served(world: dict[str, Any]) -> None:
    font = world["client"].get("/theme/heading.woff2")
    assert font.status_code == 200 and font.headers["content-type"] == "font/woff2"
    assert font.content == FONT.read_bytes()
