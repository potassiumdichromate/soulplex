import os, tempfile
from pathlib import Path

os.environ["SOULPLEX_SKIP_DOTENV"] = "1"  # a developer's .env must not leak into tests
# TEST_DATABASE_URL runs the suite on PostgreSQL (CI does both). Every table in it is dropped between tests.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or "sqlite:///" + str(Path(tempfile.mkdtemp()) / "test.db")
os.environ["APP_ENV"] = "development"
os.environ["APP_ORIGIN"] = "http://testserver"
os.environ["AI_API_KEY"] = "test-key"
os.environ["AI_MODEL"] = "test-model"
os.environ["SOULPLEX_FIXTURE_PASSWORD"] = "fixture-password-ok"
os.environ.pop("DEMO_MODE", None)
import asyncio

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.db import Base, engine, init_db
from app.seed import seed
import app.claims as claims
import app.usage as usage


@pytest.fixture(scope="session", autouse=True)
def database():
    """Tables exist before the first test, so any file or single test can run on its own."""
    Base.metadata.drop_all(engine)
    init_db()


@pytest.fixture(autouse=True)
def provider_stubs(monkeypatch):
    import app.main as main
    import app.worker as worker
    from provider_stub import assess, interview, moderate, run_dialogue

    # The app writes its usage log every few seconds, in the background. Tests flush it themselves: a background write
    # that lands in the middle of one would bring in rows from the test before it.
    async def idle():
        await asyncio.Event().wait()

    monkeypatch.setattr(main, "flush_usage_forever", idle)
    with usage._lock:
        usage._pending.clear()
    monkeypatch.setattr(main, "mail_ready", lambda: True)
    monkeypatch.setattr(main, "send_auth_email", lambda *args, **kwargs: None)
    # The claim check has its own tests (test_claims.py). Elsewhere every line passes it.
    async def nothing_invented(line, actor, lines, names=()):
        return [], [], 0

    async def all_supported(statements, a, b, dialogue):
        return set(range(len(statements))), 0

    monkeypatch.setattr(claims, "check", nothing_invented)
    monkeypatch.setattr(claims, "supported", all_supported)
    monkeypatch.setattr(main, "interview", interview)
    monkeypatch.setattr(main, "moderate", moderate)
    monkeypatch.setattr(worker, "run_dialogue", run_dialogue)
    monkeypatch.setattr(worker, "assess", assess)


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    with TestClient(app) as client:
        seed()
        yield client


@pytest.fixture()
def login(client):
    def sign(persona="maya"):
        r = client.post(
            "/api/auth/login",
            json={
                "email": persona + "@demo.soulplex.local",
                "password": "fixture-password-ok",
            },
        )
        assert r.status_code == 200, r.text
        client.headers["X-CSRF-Token"] = r.json()["csrf"]
        if r.json()["user"].get("role") == "admin":
            from operator_proof import prove

            prove(client)
        return r.json()["user"]

    return sign
