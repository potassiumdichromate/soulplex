"""A broken page is reported with the line of our code it broke at, and without anything about the member."""

import json
import re

import pytest

from app import alerts, errors
from app.main import app
from ids import uid

SECRETS = ["Omar", "Al Farsi", "karak at midnight", "omar@people.example", "+971501234567", "tok_5f2e9c1b7a", "203.0.113.9"]
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1 Instagram 361.0 (Omar Al Farsi)"
REPORT = {"kind": "screen", "what": "null_read", "type": "TypeError", "page": "dates", "width": 390, "react": 0,
          "frames": [{"file": "Dates-abc123.js", "line": 1, "col": 15}]}


@pytest.fixture(autouse=True)
def out(monkeypatch, tmp_path, caplog):
    """Everything that leaves: the alert channel, Sentry, the log. The rest runs at once instead of in the background."""
    alerts._sent.clear()
    alerts._seen.clear()
    errors._loud.clear()
    monkeypatch.setattr(errors, "_quiet_until", 0)
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    monkeypatch.setenv("SENTRY_DSN", "https://abc@o1.ingest.de.sentry.io/42")
    monkeypatch.setenv("STATIC_DIR", str(tmp_path))
    (tmp_path / "maps").mkdir()
    # columns 1 to 10 come from line 7 of Dates.tsx, 11 and on from line 212
    (tmp_path / "maps" / "Dates-abc123.js.map").write_text(json.dumps(
        {"version": 3, "sources": ["../../src/pages/Dates.tsx"], "mappings": "AAMA,UA6MA"}))
    got = {"alerts": [], "sentry": [], "log": caplog}
    monkeypatch.setattr(alerts, "_in_background", lambda url, text: got["alerts"].append(text))
    monkeypatch.setattr(alerts, "_post", lambda url, text: got["alerts"].append(text))
    monkeypatch.setattr(errors, "_aside", lambda fn, *args: fn(*args))

    class Taken:
        status_code = 200

        def raise_for_status(self):
            pass

    def post(url, content, headers, timeout):
        got["sentry"].append((url, content, headers))
        return Taken()

    monkeypatch.setattr("httpx.post", post)
    return got


def everything(got):
    ours = [r.getMessage() for r in got["log"].records if r.name.startswith("soulplex")]
    return json.dumps([got["alerts"], got["sentry"], ours], ensure_ascii=False)


def event(got, n=-1):
    return json.loads(got["sentry"][n][1].split("\n")[2])


def test_the_team_hears_which_line_broke_on_what_kind_of_phone(client, out):
    client.cookies.clear()  # the sign-in page can break too
    r = client.post("/api/page-error", json=REPORT, headers={"User-Agent": PHONE})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert out["alerts"] == ["Soulplex alert (web): page_broke — a page stopped: read something from an empty value, "
                             "at src/pages/Dates.tsx:212, dates page, iOS 18, Safari 18, inside Instagram"]
    url, content, headers = out["sentry"][0]
    assert url == "https://o1.ingest.de.sentry.io/api/42/envelope/" and "sentry_key=abc" in headers["X-Sentry-Auth"]
    head, item, body, end = content.split("\n")
    assert json.loads(item) == {"type": "event", "length": len(body)} and json.loads(head)["event_id"] == json.loads(body)["event_id"] and end == ""
    e = event(out)
    assert e["tags"]["os"] == "iOS 18" and e["tags"]["inside"] == "Instagram" and e["transaction"] == "dates"
    assert e["exception"]["values"][0]["stacktrace"]["frames"] == [{"filename": "src/pages/Dates.tsx", "lineno": 212, "in_app": True}]
    assert "user" not in e and "request" not in e and "server_name" not in e


@pytest.mark.parametrize("field", ["kind", "what", "type", "page"])
def test_words_in_any_field_never_get_through(client, out, field):
    for secret in SECRETS:
        client.post("/api/page-error", json={**REPORT, field: secret}, headers={"User-Agent": PHONE + secret, "Referer": "http://testserver/#reset=" + secret})
    assert out["sentry"]
    assert not [s for s in SECRETS if s in everything(out)]


def test_a_made_up_script_or_field_never_gets_through(client, out):
    r = client.post("/api/page-error", json={**REPORT, "message": "Omar said hi"})
    assert r.status_code == 422
    assert client.post("/api/page-error", json={**REPORT, "frames": [{"file": "../Omar Al Farsi.js", "line": 1, "col": 1}]}).status_code == 422
    assert not out["sentry"]
    # a name that could be a script, from no build of ours: the name itself is not repeated
    client.post("/api/page-error", json={**REPORT, "frames": [{"file": "Omar.js", "line": 1, "col": 1}, {"file": "Dates-abc123.js", "line": 99, "col": 1}]})
    assert "an older version of the site" in out["alerts"][0] and "Omar" not in everything(out)


def test_nothing_ties_a_report_to_the_member(client, login, out):
    login("maya")
    client.post("/api/page-error", json=REPORT, headers={"User-Agent": PHONE, "CF-Connecting-IP": "203.0.113.9"})
    sent = everything(out)
    assert uid("maya") not in sent and "maya" not in sent.lower() and client.cookies.get("soulplex_session") not in sent and "testclient" not in sent


def test_one_visitor_cannot_flood_the_team(client, out):
    for n in range(errors.A_DAY + 5):
        assert client.post("/api/page-error", json={**REPORT, "frames": []}).json() == {"ok": True}
    assert len(out["sentry"]) == errors.A_DAY and len(out["alerts"]) == 1  # the same fault is told once
    assert client.post("/api/page-error", content=b"x" * 5000, headers={"Content-Type": "application/json"}).status_code == 413


def test_many_different_faults_reach_the_channel_a_few_at_a_time(out):
    for page in sorted(errors.PAGES):
        errors.page(errors.PageError(page=page))
    assert len(out["alerts"]) == errors.LOUD_AN_HOUR and len(out["sentry"]) == len(errors.PAGES)


def test_a_request_that_fails_is_reported_without_what_was_in_it(client, login, out, monkeypatch):
    import app.main as main
    from fastapi.testclient import TestClient

    def broken(*args, **kwargs):
        raise KeyError("Omar Al Farsi wrote: karak at midnight")

    login("maya")
    monkeypatch.setattr(main, "own_profile", broken)
    quiet = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
    r = quiet.get("/api/me?next=tok_5f2e9c1b7a")
    assert r.status_code == 500 and "having trouble" in r.json()["detail"] and "Omar" not in r.text
    assert len(out["alerts"]) == 1 and "server_error — KeyError at app/main.py:" in out["alerts"][0] and "during GET /api/me" in out["alerts"][0]
    frames = event(out)["exception"]["values"][0]["stacktrace"]["frames"]
    assert frames[-1]["filename"] == "app/main.py" and all(f["filename"].startswith("app/") for f in frames)
    assert not [s for s in SECRETS if s in everything(out)]


def test_an_address_with_an_id_is_reported_without_it(client, login, out, monkeypatch):
    import app.main as main
    from fastapi.testclient import TestClient

    login("maya")
    route = next(r for r in _routes(app.routes) if r.path == "/api/scenes/{sid}" and "GET" in r.methods)
    name = route.endpoint.__name__
    monkeypatch.setattr(main, "me", lambda *a, **k: 1 / 0)
    quiet = TestClient(app, raise_server_exceptions=False, cookies=client.cookies)
    assert quiet.get("/api/scenes/karak-at-midnight").status_code == 500, name
    assert "during GET /api/scenes/{sid}" in out["alerts"][0] and "karak" not in everything(out)


def _routes(routes):
    for r in routes:
        inner = getattr(r, "original_router", None) or (r if not hasattr(r, "methods") and hasattr(r, "routes") else None)
        if inner is not None:
            yield from _routes(inner.routes)
        elif hasattr(r, "methods"):
            yield r


def test_a_worker_that_crashes_is_reported(client, out, monkeypatch):
    import asyncio

    import app.worker as worker

    async def broken():
        raise ValueError("Omar Al Farsi")

    monkeypatch.setattr(worker, "process_one", broken)
    monkeypatch.setenv("SOULPLEX_SERVICE", "worker")
    with pytest.raises(ValueError):
        asyncio.run(worker.loop())
    assert [a for a in out["alerts"] if "worker_crashed" in a] and event(out)["tags"]["part"] == "worker"
    assert not [s for s in SECRETS if s in everything(out)]


@pytest.mark.parametrize("bad", ["", "not a dsn", "http://abc@o1.ingest.sentry.io/42", "https://o1.ingest.sentry.io/42", "https://abc@o1.ingest.sentry.io/", "https://abc@o1:x/42"])
def test_without_a_proper_dsn_nothing_goes_to_sentry(client, out, monkeypatch, bad):
    monkeypatch.setenv("SENTRY_DSN", bad)
    assert errors.dsn() is None and errors.receiver() == "" and not errors.test_event()
    client.post("/api/page-error", json=REPORT)
    assert not out["sentry"] and out["alerts"]  # the channel still hears of it
    assert not bad or "abc" not in everything(out)


def test_sentry_being_down_changes_nothing(client, out, monkeypatch):
    def down(*a, **k):
        raise OSError("no route to https://abc@o1")

    monkeypatch.setattr("httpx.post", down)
    assert client.post("/api/page-error", json=REPORT).status_code == 200
    assert out["alerts"] and "abc@" not in everything(out)


def test_the_privacy_notice_names_who_collects_them(client, monkeypatch):
    assert "<li>Sentry, to collect" in client.get("/privacy").text
    monkeypatch.delenv("SENTRY_DSN")
    page = client.get("/privacy").text
    assert "Sentry" not in page and "If a page breaks" in page


def test_browser_and_server_pick_from_the_same_lists():
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "frontend/src/report.ts"
    text = src.read_text(encoding="utf-8")
    assert set(re.findall(r'^  \["(\w+)", /', text, re.M)) <= set(errors.WHAT)
    listed = {name: set(re.findall(r'"(\w+)"', re.search(rf"const {name} = \[(.*?)\]", text, re.S).group(1))) for name in ("TYPES", "PAGES")}
    assert listed["TYPES"] | {"Error"} == errors.TYPES and listed["PAGES"] | {"front", "setup"} == errors.PAGES  # setup is a screen of the phone app


def test_a_server_without_memory_does_not_call_the_password_wrong(client, out, monkeypatch):
    import hashlib

    def none_left(*args, **kwargs):
        raise ValueError("[digital envelope routines] malloc failure")

    with monkeypatch.context() as m:
        m.setattr(hashlib, "scrypt", none_left)
        for _ in range(alerts.REPEATS):
            r = client.post("/api/auth/login", json={"email": "maya@example.com", "password": "karak at midnight"})
            assert r.status_code == 503 and "busy" in r.json()["detail"] and "incorrect" not in r.json()["detail"]
    assert [a for a in out["alerts"] if "out_of_memory" in a] and "karak" not in everything(out)
    assert client.post("/api/auth/login", json={"email": "maya@example.com", "password": "not the password"}).status_code == 401


def test_a_phone_that_loses_its_connection_is_not_a_fault(client, out):
    """Halfway through sending a message. It happens all day on phones, so it must neither crash nor alert."""
    import asyncio

    async def hang_up(path):
        said = [{"type": "http.request", "body": b'{"message": "karak at', "more_body": True}, {"type": "http.disconnect"}]

        async def receive():
            return said.pop(0) if said else {"type": "http.disconnect"}

        async def send(message):
            pass

        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "path": path, "raw_path": path.encode(), "scheme": "http",
                   "query_string": b"", "root_path": "", "client": ("203.0.113.9", 1), "server": ("testserver", 80),
                   "headers": [(b"host", b"testserver"), (b"content-type", b"application/json"), (b"content-length", b"200")]}, receive, send)

    for path in ("/api/chat", "/api/auth/login", "/api/page-error"):
        asyncio.run(hang_up(path))
    assert not out["alerts"] and not out["sentry"] and "server_error" not in everything(out)


def test_someone_who_leaves_before_the_answer_is_not_a_fault(client, out, tmp_path, monkeypatch):
    """A page closed while a file is on its way: the framework calls that an error. The team shouldn't hear about it."""
    import asyncio

    from app import mobile_web

    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "clip.mp4").write_bytes(b"0" * 300_000)
    monkeypatch.setattr(mobile_web, "ROOT", tmp_path)
    monkeypatch.setenv("MOBILE_WEB", "1")

    async def leave(path):
        said = [{"type": "http.request", "body": b"", "more_body": False}]

        async def receive():
            return said.pop(0) if said else {"type": "http.disconnect"}

        async def send(message):
            pass

        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "path": path, "raw_path": path.encode(), "scheme": "http",
                   "query_string": b"", "root_path": "", "client": ("203.0.113.9", 1), "server": ("testserver", 80), "headers": [(b"host", b"testserver")]}, receive, send)

    for path in ("/app/clip.mp4", "/app/", "/api/health", "/api/me") * 5:
        asyncio.run(leave(path))
    assert not out["alerts"] and not out["sentry"] and "server_error" not in everything(out)


def test_a_real_fault_is_still_reported_when_they_have_left(client, out, monkeypatch):
    import asyncio

    from app import main

    class Left:
        async def is_disconnected(self):
            return True

    async def broken(_request):
        raise RuntimeError("No response, but for another reason")

    with pytest.raises(RuntimeError):
        asyncio.run(main.answer(Left(), broken))


def test_the_phone_app_names_the_line_of_its_own_source(client, out, monkeypatch):
    """The build in this repository, as it is served: its scripts have names like [id]-0c36….js."""
    from pathlib import Path

    from app import mobile_web

    root = Path(__file__).resolve().parents[2] / "mobile-web"
    monkeypatch.setattr(mobile_web, "ROOT", root)
    scripts = root / "_expo/static/js/web"
    maps = {p.name[:-4] for p in (root / "maps").glob("*.map")}
    assert maps and maps <= {p.name for p in scripts.glob("*.js")} and not list(scripts.glob("*.map"))
    assert not any("sourceMappingURL" in p.read_text(encoding="utf-8")[-400:] for p in scripts.glob("*.js"))
    name = next(n for n in sorted(maps) if n.startswith("[id]-"))
    line, col = next((i + 1, text.index("useLocalSearchParams")) for i, text in enumerate((scripts / name).read_text(encoding="utf-8").split("\n")) if "useLocalSearchParams" in text)
    client.post("/api/page-error", json={"kind": "screen", "what": "null_read", "type": "TypeError", "page": "dates", "width": 390, "frames": [{"file": name, "line": line, "col": col}]})
    said = event(out)
    assert said["tags"]["part"] == "phone app"
    assert re.search(r"phone/src/app/[\w()\[\]/-]+\.tsx:\d+", everything(out)), everything(out)
