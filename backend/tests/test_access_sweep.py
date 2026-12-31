"""Attacks on every route the app has. The routes are read from the app, so a new one is covered the day it's added."""

import asyncio
import itertools
import json

import pytest

from app.db import Memory, Scene, SessionLocal, User
from app.main import app
from app.worker import process_one
from ids import seen, uid


def every_route(routes=None):
    for r in app.routes if routes is None else routes:
        inner = getattr(r, "original_router", None) or (r if not hasattr(r, "methods") and hasattr(r, "routes") else None)
        if inner is not None:
            yield from every_route(inner.routes)
        elif hasattr(r, "methods"):
            for method in sorted(r.methods - {"HEAD", "OPTIONS"}):
                yield method, r.path


ROUTES = sorted({r for r in every_route() if r[1].startswith("/api/")})
WRITES = [r for r in ROUTES if r[0] != "GET"]
# Open on purpose: they answer the same to everyone, or carry their own secret.
OPEN = {
    "/api/openapi.json", "/api/docs", "/api/health", "/api/health/worker", "/api/auth/register", "/api/auth/login",
    "/api/auth/verify-email", "/api/auth/request-reset", "/api/auth/reset-password", "/api/public/island",
    "/api/public/dates/{sid}", "/api/emails/off", "/api/onboarding/schema", "/api/personality/inventory",
    "/api/minds/connect/callback", "/api/early-access", "/api/page-error",
}


def fill(path, value="x" * 32):
    while "{" in path:
        a, b = path.index("{"), path.index("}")
        path = path[:a] + value + path[b + 1:]
    return path


def test_the_sweep_sees_the_whole_app():
    assert len(ROUTES) > 80 and ("DELETE", "/api/account") in ROUTES and ("PUT", "/api/privacy/permissions") in ROUTES
    assert OPEN <= {p for _, p in ROUTES}


# A body each route would accept, where an empty one stops at validation before the sign-in check.
def bodies(path):
    return [{}, *BODY.get(path, [])]


BODY = {
    "/api/account": [{"confirmation": "DELETE", "password": "x"}], "/api/chat": [{"message": "hello there"}],
    "/api/memories": [{"category": "values", "content": "xyz", "visibility": "private"}],
    "/api/memories/{mid}": [{"content": "xyz", "visibility": "private", "status": "approved", "expected_version": 1}],
    "/api/scenes": [{"partner_id": "x", "venue": "cafe"}], "/api/scenes/{sid}/respond": [{"accept": True}],
    "/api/scenes/{sid}/participation": [{"reviewed": True, "decision": "accept"}], "/api/scenes/{sid}/chat": [{"start": True}],
    "/api/scenes/{sid}/messages": [{"text": "x"}], "/api/reports": [{"target_id": "x", "reason": "x" * 20}],
    "/api/admin/mfa/verify": [{"code": "123456"}], "/api/admin/users/{uid}": [{"verified": True, "disabled": False}],
    "/api/agent/explore": [{"count": 1}], "/api/settings": [{"public_dates": True}],
}


@pytest.mark.parametrize("method,path", [r for r in ROUTES if r[1] not in OPEN])
def test_nothing_answers_a_stranger(client, method, path):
    client.cookies.clear()
    got = {client.request(method, fill(path), json=b).status_code if method != "GET" else client.get(fill(path)).status_code for b in bodies(path)}
    assert got <= {401, 422} and (method != "GET" or got == {401}) and (path not in BODY or 401 in got), got


@pytest.mark.parametrize("method,path", [r for r in WRITES if r[1] not in OPEN])
def test_no_write_works_from_another_site(client, login, method, path):
    login("maya")
    client.headers.pop("X-CSRF-Token")
    got = {client.request(method, fill(path), json=b).status_code for b in bodies(path)}
    assert got <= {403, 422} and (path not in BODY or 403 in got), got
    login("maya")
    r = client.request(method, fill(path), json={}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


@pytest.mark.parametrize("method,path", [r for r in ROUTES if r[1].startswith("/api/admin")])
def test_operator_pages_refuse_members(client, login, method, path):
    login("maya")
    got = {client.request(method, fill(path), json=b).status_code if method != "GET" else client.get(fill(path)).status_code for b in bodies(path)}
    assert got <= {403, 422} and (method != "GET" or got == {403}), got


@pytest.fixture()
def date(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    while asyncio.run(process_one()):
        pass
    return sid


SCENE_ROUTES = [r for r in ROUTES if r[1].startswith("/api/scenes/{sid}")]


@pytest.mark.parametrize("method,path", SCENE_ROUTES)
def test_a_third_member_cannot_touch_or_detect_someone_elses_date(client, login, date, method, path):
    login("karan")
    valid = (BODY.get(path) or [{"met": True, "represented_accurately": True, "second_date": "yes"}, {"rating": "yes"}])
    for body in [{}, *valid]:
        send = (lambda url: client.get(url)) if method == "GET" else (lambda url: client.request(method, url, json=body))
        real, made_up = send(path.replace("{sid}", date)), send(path.replace("{sid}", "0" * 32))
        assert real.status_code in (404, 422) and (real.status_code, real.json()) == (made_up.status_code, made_up.json())


def test_someone_elses_memory_cannot_be_read_changed_or_removed(client, login):
    login("maya")
    mine = client.post("/api/memories", json={"category": "values", "content": "A private thing.", "visibility": "private"}).json()
    login("arjun")
    url = "/api/memories/" + mine["id"]
    assert client.patch(url, json=BODY["/api/memories/{mid}"][0]).status_code == 404
    assert client.delete(url).status_code == 404 and client.post(url + "/confirm").status_code == 404
    with SessionLocal() as db:
        assert db.get(Memory, mine["id"]).content == "A private thing."


def test_internal_ids_never_leave_and_never_work(client, login, date):
    login("maya")
    everything = "".join(client.get(p).text for p in ("/api/scenes", "/api/scenes/" + date, "/api/dates", "/api/candidates", "/api/search", "/api/insights", "/api/island", "/api/export"))
    assert uid("arjun") not in everything and uid("karan") not in everything
    assert client.post("/api/blocks/" + uid("arjun")).status_code == 404
    assert client.post("/api/scenes", json={"partner_id": uid("arjun"), "venue": "cafe"}).status_code in (404, 409)


def fine(r):
    """503 is a planned answer: no worker or no Hello Minds in a test."""
    return r.status_code < 500 or (r.status_code == 503 and ("state" in r.json() or "Hello Minds" in r.text))


NASTY = [
    None, True, "\ud800", 0, -1, 10**30, 1.5, "", "\x00", "a\x00b", "\ud83d\ude00" * 3, "' OR 1=1 --", "<script>alert(1)</script>", "../../etc/passwd",
    "%00", "x" * 5000, [], [None], {}, {"a": {"b": {}}}, "\u202e\u200b",
]


@pytest.mark.parametrize("method,path", WRITES)
def test_junk_is_refused_not_crashed_on(client, login, method, path):
    """No request, however malformed, may produce a server error."""
    if path == "/api/account":
        return
    login("operator" if path.startswith("/api/admin") else "maya")
    good = (BODY.get(path) or [SHAPES.get(path, {})])[0]
    tries = [None, [], "x", *({**good, key: bad} for key, bad in itertools.product(good, NASTY))]
    for body in tries:
        r = client.request(method, fill(path), content=json.dumps(body), headers={"Content-Type": "application/json"})
        assert fine(r), (body, r.status_code, r.text[:200])
        if r.status_code == 401:
            login("operator" if path.startswith("/api/admin") else "maya")
    for bad_id in ("\x00", "%00", "x" * 3000, "..%2f..%2f", "%F0%9F%98%80", "'--"):
        if "{" in path:
            r = client.request(method, fill(path, bad_id.replace("\x00", "%00")), json=good)
            assert fine(r), (bad_id, r.status_code)


SHAPES = {
    "/api/auth/register": {"name": "T", "age": 30, "city": "Dubai", "gender": "woman", "seeking": ["man"], "age_min": 25, "age_max": 40, "intent": "dating", "email": "t@example.com", "password": "long enough password", "consent": True, "invite": "x"},
    "/api/auth/login": {"email": "maya@demo.soulplex.local", "password": "x"}, "/api/auth/request-reset": {"email": "t@example.com"},
    "/api/auth/reset-password": {"token": "x" * 40, "password": "long enough password"}, "/api/auth/verify-email": {"token": "x" * 40},
    "/api/profile": {"name": "T", "age": 30, "city": "Dubai", "gender": "woman", "seeking": ["man"], "age_min": 25, "age_max": 40, "intent": "dating", "contact": "", "discovery": True},
    "/api/about": {"prompts": []}, "/api/face": {"kind": "illustrated", "spec": {"skin": 1}, "photo": "x", "public": "x", "style": "x", "reveal": "mutual"},
    "/api/blocks/{target}": {}, "/api/scenes/{sid}/feedback": {"met": True, "represented_accurately": True, "second_date": True},
    "/api/scenes/{sid}/representation": {"rating": "yes", "line": 1, "note": "x", "answers": {}},
    "/api/onboarding/state": {"step": "x", "data": {}}, "/api/onboarding/age": {"age": 30, "adult": True},
    "/api/onboarding/range": {"age_min": 25, "age_max": 40, "city": "Dubai"}, "/api/onboarding/answers/{field_id}": {"option_ids": ["x"], "free_text": "x"},
    "/api/onboarding/page": {"answers": {}, "page": "x"}, "/api/onboarding/preview": {"field_id": "x", "text": "x"},
    "/api/onboarding/preview/approve": {"items": [], "field_id": "x", "text": "x"}, "/api/onboarding/facts/{field_id}": {"field_id": "x", "permission_scope": "shareable"},
    "/api/onboarding/choices": {"grants": {"allow_matching": True}, "facts": {}, "previous": {}}, "/api/privacy/permissions": {"grants": {"allow_matching": True}},
    "/api/privacy/revoke": {"purpose": "allow_matching"}, "/api/twin/voice": {"voice": "warm"}, "/api/personality/responses": {"responses": {}},
    "/api/personality/scope": {"scope": "private"}, "/api/agent/mind/skills": {"skills": []}, "/api/trust/identity": {"method": "x"},
    "/api/calibration/{scenario_id}/owner": {"option": "x", "why": "x"}, "/api/calibration/{scenario_id}/review": {"verdict": "x"},
    "/api/calibration/{scenario_id}/correction": {"text": "x"}, "/api/minds/connect/host": {"host": "x"}, "/api/transcribe": {},
}


@pytest.mark.parametrize("query", ["q=%00", "q=" + "x" * 5000, "offset=-1", "limit=-5", "limit=999999999999999999999", "offset=99999999999999999999", "sort=x&type=%00&status='", "days=-9", "days=1e9", "m=%00&k=%00", "state=%00&code=%00", "intent=%00"])
def test_junk_in_the_address_is_refused_too(client, login, query):
    login("maya")
    for method, path in ROUTES:
        if method == "GET" and not path.startswith("/api/admin"):
            r = client.get(fill(path) + "?" + query, follow_redirects=False)
            assert fine(r), (path, r.status_code, r.text[:200])
    login("operator")
    for method, path in ROUTES:
        if method == "GET" and path.startswith("/api/admin"):
            assert fine(client.get(fill(path) + "?" + query)), path


def test_an_empty_message_is_not_a_message(client, login, date):
    for who in ("maya", "arjun"):
        login(who)
        client.put(f"/api/scenes/{date}/participation", json={"reviewed": True, "decision": "accept"})
    for who in ("maya", "arjun"):
        login(who)
        client.post(f"/api/scenes/{date}/chat", json={"start": True})
    assert client.post(f"/api/scenes/{date}/messages", json={"text": " \u200b\n "}).status_code == 422
    assert client.get(f"/api/scenes/{date}/messages").json() == []


@pytest.mark.parametrize("raw", [b'{"text": "a\\u0000b"}', b'{"text": "\\ud83d"}', '{"text": "\\u0000"}'.encode("utf-16"), b'{"text": "\x00"}'])
def test_characters_the_database_cannot_store(client, login, raw):
    login("maya")
    assert client.post("/api/scenes/x/messages", content=raw, headers={"Content-Type": "application/json"}).status_code == 400


def test_real_emoji_and_backslashes_are_ordinary_text(client, login):
    login("maya")
    for text in ("Coffee \U0001f600", "a literal \\u0000 in text", "\u0645\u0631\u062d\u0628\u0627"):
        body = json.dumps({"category": "interests", "content": text, "visibility": "private"})
        r = client.post("/api/memories", content=body, headers={"Content-Type": "application/json"})
        assert r.status_code == 200 and r.json()["content"] == text


def test_pausing_is_not_a_refusal(client, login):
    """Turning matching off cancels what is waiting. It must not read as "they declined", nor rest the pair."""
    login("arjun")
    client.put("/api/settings", json={"auto_accept": False})
    login("maya")
    body = {"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}
    sid = client.post("/api/scenes", json=body).json()["id"]
    client.put("/api/privacy/permissions", json={"grants": {"allow_matching": False}})
    client.put("/api/privacy/permissions", json={"grants": {"allow_matching": True}})
    view = client.get("/api/scenes/" + sid).json()
    assert view["status"] == "failed" and "cancelled" in view["error"]
    again = client.post("/api/scenes", json=body)
    assert again.status_code == 200 and again.json()["id"] != sid
    login("arjun")
    assert client.post(f"/api/scenes/{sid}/respond", json={"accept": True}).status_code == 409
