"""The privacy notice and terms: there before signing in, true to how the site is set up, and agreed to by version."""

from sqlalchemy import select

from app import legal
from app.db import Event, SessionLocal


def test_both_pages_open_without_signing_in(client, monkeypatch):
    monkeypatch.setenv("SITE_OWNER", "Example <b>FZ</b> LLC")
    monkeypatch.setenv("CONTACT_EMAIL", "privacy@example.com")
    for path in ("/privacy", "/terms"):
        r = client.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
        assert "Example &lt;b&gt;FZ&lt;/b&gt; LLC" in r.text and "mailto:privacy@example.com" in r.text
        assert "<script" not in r.text and "script-src 'self'" in r.headers["content-security-policy"]
    assert client.get("/api/health").json()["notice"] is True


def test_it_says_when_nobody_is_named(client, login, monkeypatch):
    monkeypatch.delenv("SITE_OWNER", raising=False)
    monkeypatch.setenv("CONTACT_EMAIL", 'x"@example.com')  # not an address that may go in a link
    assert client.get("/api/health").json()["notice"] is False
    assert "mailto:" not in client.get("/privacy").text
    login("operator")
    assert client.get("/api/admin").json()["safety"]["notice"] is False


def test_the_notice_names_what_is_switched_on(client, monkeypatch):
    for name in ("AI_PROVIDER", "AI_BASE_URL", "MODERATION_API_KEY", "TRANSCRIBE_MODEL", "BACKUP_RETENTION_DAYS"):
        monkeypatch.delenv(name, raising=False)
    page = client.get("/privacy").text
    assert "OpenAI" in page and "Voice notes" not in page and "up to 35 days" in page
    monkeypatch.setenv("AI_PROVIDER", "0g")
    monkeypatch.setenv("TRANSCRIBE_MODEL", "whisper-1")
    monkeypatch.setenv("BACKUP_RETENTION_DAYS", "14")
    page = client.get("/privacy").text
    assert "0G" in page and "OpenAI" not in page and "Voice notes" in page and "up to 14 days" in page
    monkeypatch.setenv("MODERATION_API_KEY", "k")  # safety checks then go to OpenAI
    assert "0G and OpenAI" in client.get("/privacy").text


def test_sign_up_records_which_version_was_shown(client):
    from test_hardening import REG

    assert client.post("/api/auth/register", json=REG).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(Event.resource).where(Event.kind == "service_consent_v1")) == legal.VERSION
