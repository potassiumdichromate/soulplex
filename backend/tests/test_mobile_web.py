"""The phone web app is served beside the API without changing anything for existing visitors."""

import pytest

import app.mobile_web as mobile
from app.main import app
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient
from starlette.requests import Request

IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36"
TABLET = "Mozilla/5.0 (Linux; Android 15; SM-X710) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"
DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0 Safari/537.36"


@pytest.fixture()
def build(tmp_path, monkeypatch):
    root = tmp_path / "mobile-web"
    (root / "_expo/static/js").mkdir(parents=True)
    (root / "world/models").mkdir(parents=True)
    (root / "index.html").write_text("<html>app</html>")
    (root / "_expo/static/js/entry-abc.js").write_text("1")
    (root / "world/world.js").write_text("2")
    (root / "world/world.0123456789abcdef.js").write_text("3")
    (root / "world/models/a.glb").write_bytes(b"glb")
    (root / "clip.mp4").write_bytes(bytes(range(100)))
    (root / ".soulplex-web-build").write_text("x")
    (root / "maps").mkdir()
    (root / "maps/entry-abc.js.map").write_text("secret")
    (tmp_path / "secret.js").write_text("secret")
    monkeypatch.setattr(mobile, "ROOT", root)
    monkeypatch.setenv("MOBILE_WEB", "1")
    return root


@pytest.fixture()
def web():
    return TestClient(app, follow_redirects=False)


def ask(ua, query="", cookie=""):
    headers = [(b"user-agent", ua.encode())] + ([(b"cookie", cookie.encode())] if cookie else [])
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": headers})


def test_screens_and_files(build, web):
    for path in ("/app/", "/app/world", "/app/date/some-id/replay", "/app/settings/account"):
        r = web.get(path)
        assert r.status_code == 200 and r.text == "<html>app</html>" and r.headers["cache-control"] == "no-cache"
    js = web.get("/app/_expo/static/js/entry-abc.js")
    assert js.headers["content-type"].startswith("text/javascript") and "immutable" in js.headers["cache-control"]
    assert web.get("/app/world/world.js").headers["cache-control"] == "no-cache"
    assert "immutable" in web.get("/app/world/world.0123456789abcdef.js").headers["cache-control"]
    assert web.get("/app/world/models/a.glb").headers["content-type"] == "model/gltf-binary"
    assert web.get("/app").headers["location"] == "/app/"


def test_a_missing_file_is_not_answered_with_the_page(build, web):
    for path in ("/app/_expo/static/js/gone.js", "/app/nothing.webp", "/app/world/models/b.glb"):
        assert web.get(path).status_code == 404


def test_nothing_outside_the_build_is_served(build, web):
    for path in ("/app/../secret.js", "/app/%2e%2e/secret.js", "/app/..%2fsecret.js", "/app/..%5csecret.js", "/app/_expo/../../secret.js", "/app/.soulplex-web-build", "/app//etc/passwd"):
        r = web.get(path)
        assert "secret" not in r.text and "x" != r.text
    assert mobile._find("../secret.js") is None
    assert mobile._find(str(build.parent / "secret.js")) is None
    assert mobile._find("a\x00b") is None
    for path in ("/app/maps/entry-abc.js.map", "/app/MAPS/entry-abc.js.map", "/app/world/../maps/entry-abc.js.map", "/app/maps%2fentry-abc.js.map"):
        assert "secret" not in web.get(path).text  # where our code came from is for the error reports only


def test_phones_can_ask_for_part_of_a_video(build, web):
    r = web.get("/app/clip.mp4", headers={"Range": "bytes=0-9", "Accept-Encoding": "gzip"})
    assert r.status_code == 206 and r.content == bytes(range(10))
    assert r.headers["content-type"] == "video/mp4" and "content-encoding" not in r.headers


def test_the_security_headers_are_not_relaxed(build, web):
    r = web.get("/app/")
    assert r.headers["x-frame-options"] == "DENY"
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "script-src 'self' 'wasm-unsafe-eval';" in csp


def test_without_a_build_there_is_nothing_at_app(tmp_path, monkeypatch, web):
    monkeypatch.setattr(mobile, "ROOT", tmp_path / "nope")
    monkeypatch.setenv("MOBILE_WEB", "1")
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    assert web.get("/app/").status_code == 404
    assert web.get("/app").status_code == 404
    assert mobile.phone_redirect(ask(IPHONE)) is None


def test_phones_stay_on_the_current_site_until_it_is_switched_on(build, monkeypatch):
    monkeypatch.delenv("MOBILE_WEB_REDIRECT", raising=False)
    assert mobile.phone_redirect(ask(IPHONE)) is None


def test_only_phones_are_redirected(build, monkeypatch):
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    for ua in (IPHONE, ANDROID):
        r = mobile.phone_redirect(ask(ua))
        assert r.status_code == 307 and r.headers["location"] == "/app/"  # no fragment, so #verify=… survives
    for ua in (DESKTOP, TABLET, ""):
        assert mobile.phone_redirect(ask(ua)) is None


def test_a_phone_can_choose_the_full_site_and_come_back(build, monkeypatch):
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    assert mobile.phone_redirect(ask(IPHONE, "site=full")) is None
    kept = mobile.remember_choice(ask(IPHONE, "site=full"), PlainTextResponse(""), True)
    cookie = kept.headers["set-cookie"]
    assert cookie.startswith("soulplex_view=full") and "Secure" in cookie and "HttpOnly" in cookie
    assert mobile.phone_redirect(ask(IPHONE, cookie="soulplex_view=full")) is None
    back = mobile.phone_redirect(ask(IPHONE, "site=app", "soulplex_view=full"))
    assert back.headers["location"] == "/app/" and "soulplex_view" in back.headers["set-cookie"]


def test_a_phone_that_opened_app_while_it_was_off_is_not_kept_away(build, monkeypatch):
    """/app used to send them to "/?site=full", which was remembered for half a year. They never chose that."""
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    assert mobile.phone_redirect(ask(IPHONE, cookie="soulplex_site=full")).headers["location"] == "/app/"


def test_a_page_only_the_full_site_has_opens_there_once(build, monkeypatch):
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    assert mobile.phone_redirect(ask(IPHONE, "site=once")) is None
    assert "set-cookie" not in mobile.remember_choice(ask(IPHONE, "site=once"), PlainTextResponse(""), True).headers


def test_the_api_is_untouched(build, client):
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/health").json()["ok"]


@pytest.mark.parametrize("value", [None, "", "0"])
def test_there_is_one_website_unless_the_phone_app_is_switched_on(build, client, monkeypatch, value):
    monkeypatch.setenv("MOBILE_WEB_REDIRECT", "1")
    monkeypatch.delenv("MOBILE_WEB") if value is None else monkeypatch.setenv("MOBILE_WEB", value)
    assert mobile.phone_redirect(ask(IPHONE)) is None
    for path in ("/app", "/app/", "/app/dates", "/app/index.html"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/"
