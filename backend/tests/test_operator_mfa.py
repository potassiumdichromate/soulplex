"""Operators prove they hold their authenticator app before any operator page opens, once per session. Setting one
up happens on the server, so whoever learns an operator's password can't enrol their own phone."""

import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import select

from app import mfa
from app.db import SessionLocal, User

BACKEND = Path(__file__).resolve().parents[1]


def code(secret, ahead=0):
    return mfa.code_at(secret, int(time.time() // mfa.STEP) + ahead)


def sign_in(client, persona):
    """Signs in with the password only: no proof yet."""
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": persona + "@demo.soulplex.local", "password": "fixture-password-ok"})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return r.json()["user"]


def server_setup(email="operator@demo.soulplex.local"):
    """What `python -m app.mfa setup <email>` does."""
    with SessionLocal() as db:
        out = mfa.start(db, db.scalar(select(User).where(User.email == email)))
        db.commit()
    return out["secret"]


def test_a_password_alone_opens_no_operator_page(client):
    sign_in(client, "operator")
    for path in ("/api/admin", "/api/admin/ai-usage", "/api/admin/minds", "/api/admin/analytics"):
        r = client.get(path)
        assert r.status_code == 403 and r.json()["detail"] == "two_step_required", path
    assert client.get("/api/admin/mfa").json() == {"enrolled": False, "pending": False, "proven": False}


def test_the_browser_cant_start_a_setup(client):
    sign_in(client, "operator")
    assert client.post("/api/admin/mfa/setup").status_code in (404, 405)
    # With nothing set up on the server, no code can work.
    assert client.post("/api/admin/mfa/verify", json={"code": "123456"}).status_code == 401


def test_setting_up_on_the_server_and_using_it(client):
    sign_in(client, "operator")
    secret = server_setup()
    assert client.get("/api/admin/mfa").json() == {"enrolled": False, "pending": True, "proven": False}
    wrong = next(c for c in ("000000", "111111") if c not in {code(secret, d) for d in (-1, 0, 1)})
    assert client.post("/api/admin/mfa/verify", json={"code": wrong}).status_code == 401
    assert client.get("/api/admin").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 200
    assert client.get("/api/admin").status_code == 200
    assert client.get("/api/admin/mfa").json() == {"enrolled": True, "pending": False, "proven": True}
    # A new session proves itself again, and a code works only once.
    sign_in(client, "operator")
    assert client.get("/api/admin").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 401
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret, 1)}).status_code == 200
    assert client.get("/api/admin").status_code == 200
    # Signing out ends the proof with the session.
    assert client.post("/api/auth/logout").status_code == 200
    sign_in(client, "operator")
    assert client.get("/api/admin").status_code == 403


def test_members_cant_reach_any_of_it(client):
    sign_in(client, "maya")
    assert client.get("/api/admin/mfa").status_code == 403
    assert client.post("/api/admin/mfa/verify", json={"code": "123456"}).status_code == 403
    assert client.get("/api/admin").status_code == 403


def test_guessing_codes_stops_quickly(client):
    sign_in(client, "operator")
    secret = server_setup()
    good = {code(secret, d) for d in (-1, 0, 1)}
    wrong = next(c for c in (f"{n:06d}" for n in range(1000)) if c not in good)
    statuses = [client.post("/api/admin/mfa/verify", json={"code": wrong}).status_code for _ in range(12)]
    assert statuses[0] == 401 and statuses[-1] == 429
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 429  # even a right one, today


def test_a_reset_on_the_server_starts_over_and_signs_out(client):
    sign_in(client, "operator")
    secret = server_setup()
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 200
    with SessionLocal() as db:
        operator = db.scalar(select(User).where(User.email == "operator@demo.soulplex.local"))
        mfa.reset(db, operator.id)
        db.commit()
    assert client.get("/api/admin").status_code == 401  # signed out
    sign_in(client, "operator")
    assert client.get("/api/admin/mfa").json() == {"enrolled": False, "pending": False, "proven": False}


def test_the_server_commands(client):
    run = lambda *args: subprocess.run(
        [sys.executable, "-m", "app.mfa", *args], cwd=BACKEND, env=os.environ.copy(), capture_output=True, text=True, timeout=60
    )
    made = run("setup", "operator@demo.soulplex.local")
    assert made.returncode == 0, made.stderr
    assert "otpauth://totp/" in made.stdout and "key:" in made.stdout
    assert run("setup", "maya@demo.soulplex.local").returncode != 0  # not an operator
    again = run("setup", "operator@demo.soulplex.local")  # a key waiting to be confirmed is replaced, not doubled
    assert again.returncode == 0
    secret = again.stdout.split("secret=")[1].split("&")[0]
    sign_in(client, "operator")
    assert client.post("/api/admin/mfa/verify", json={"code": code(secret)}).status_code == 200
    refused = run("setup", "operator@demo.soulplex.local")  # set up: only a reset replaces it
    assert refused.returncode != 0 and "reset" in refused.stderr
    reset = run("reset", "operator@demo.soulplex.local")
    assert reset.returncode == 0 and "signed out" in reset.stdout
    assert client.get("/api/admin").status_code == 401
    assert run("setup", "operator@demo.soulplex.local").returncode == 0  # a fresh key after the reset


def test_codes_follow_the_standard():
    # RFC 6238 appendix B, SHA-1, the last six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # "12345678901234567890"
    assert mfa.code_at(secret, 59 // 30) == "287082"
    assert mfa.code_at(secret, 1111111109 // 30) == "081804"
    assert mfa.code_at(secret, 2000000000 // 30) == "279037"
