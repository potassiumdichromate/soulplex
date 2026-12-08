"""Operators prove they hold their authenticator app before any operator page opens, once per session."""

import time

from sqlalchemy import select

from app import mfa
from app.db import SessionLocal, User


def code(secret, ahead=0):
    return mfa.code_at(secret, int(time.time() // mfa.STEP) + ahead)


def sign_in(client, persona):
    """Signs in with the password only: no proof yet."""
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": persona + "@demo.soulplex.local", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return r.json()["user"]


def test_a_password_alone_opens_no_operator_page(client):
    sign_in(client, "operator")
    for path in ("/api/admin", "/api/admin/ai-usage", "/api/admin/minds"):
        r = client.get(path)
        assert r.status_code == 403 and r.json()["detail"] == "two_step_required", path
    status = client.get("/api/admin/mfa").json()
    assert status == {"enrolled": False, "proven": False}


def test_setting_up_and_using_an_authenticator(client):
    sign_in(client, "operator")
    setup = client.post("/api/admin/mfa/setup").json()
    assert setup["uri"].startswith("otpauth://totp/Soulplex%3A") and setup["secret"] in setup["uri"]
    assert client.post("/api/admin/mfa/verify", json={"code": "000000" if code(setup["secret"]) != "000000" else "111111"}).status_code == 401
    assert client.get("/api/admin").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": code(setup["secret"])}).status_code == 200
    assert client.get("/api/admin").status_code == 200
    assert client.get("/api/admin/mfa").json() == {"enrolled": True, "proven": True}
    # Set up once. A new secret can't be swapped in from the browser.
    assert client.post("/api/admin/mfa/setup").status_code == 409
    # A new session proves itself again, and a code works only once.
    sign_in(client, "operator")
    assert client.get("/api/admin").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": code(setup["secret"])}).status_code == 401
    assert client.post("/api/admin/mfa/verify", json={"code": code(setup["secret"], 1)}).status_code == 200
    assert client.get("/api/admin").status_code == 200
    # Signing out ends the proof with the session.
    assert client.post("/api/auth/logout").status_code == 200
    sign_in(client, "operator")
    assert client.get("/api/admin").status_code == 403


def test_members_cant_reach_any_of_it(client):
    sign_in(client, "maya")
    assert client.get("/api/admin/mfa").status_code == 403
    assert client.post("/api/admin/mfa/setup").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": "123456"}).status_code == 403
    assert client.get("/api/admin").status_code == 403


def test_guessing_codes_stops_quickly(client):
    sign_in(client, "operator")
    secret = client.post("/api/admin/mfa/setup").json()["secret"]
    good = {code(secret, d) for d in (-1, 0, 1)}
    wrong = next(c for c in (f"{n:06d}" for n in range(1000)) if c not in good)
    statuses = [client.post("/api/admin/mfa/verify", json={"code": wrong}).status_code for _ in range(12)]
    assert statuses[0] == 401 and statuses[-1] == 429
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 429  # even a right one, today


def test_a_reset_on_the_server_starts_over_and_signs_out(client):
    sign_in(client, "operator")
    secret = client.post("/api/admin/mfa/setup").json()["secret"]
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 200
    with SessionLocal() as db:
        operator = db.scalar(select(User).where(User.email == "operator@demo.soulplex.local"))
        mfa.reset(db, operator.id)
        db.commit()
    assert client.get("/api/admin").status_code == 401  # signed out
    sign_in(client, "operator")
    assert client.get("/api/admin/mfa").json() == {"enrolled": False, "proven": False}


def test_codes_follow_the_standard():
    # RFC 6238 appendix B, SHA-1, the last six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
    assert mfa.code_at(secret, 59 // 30) == "287082"
    assert mfa.code_at(secret, 1111111109 // 30) == "081804"
    assert mfa.code_at(secret, 2000000000 // 30) == "279037"
