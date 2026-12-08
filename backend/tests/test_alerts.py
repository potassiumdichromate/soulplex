"""The worker's heartbeat, and alerts that reach an operator without carrying anyone's personal data."""

import asyncio
import json
import time

import pytest

from app import alerts
from app.db import SessionLocal, Setting


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    alerts._sent.clear()
    alerts._seen.clear()
    sent = []
    monkeypatch.setattr(alerts, "_post", lambda url, text: sent.append((url, text)))
    monkeypatch.setattr(alerts, "_in_background", lambda url, text: alerts._post(url, text))
    return sent


def test_health_says_whether_the_worker_keeps_up(client):
    assert client.get("/api/health").json()["worker"] == "never"
    assert client.get("/api/health/worker").status_code == 503
    alerts.beat(jobs=3)
    assert client.get("/api/health").json()["worker"] == "ok"
    r = client.get("/api/health/worker")
    assert r.status_code == 200 and r.json()["state"] == "ok"
    with SessionLocal() as db:
        db.merge(Setting(key=alerts.HEARTBEAT, value=json.dumps({"at": time.time() - 600})))
        db.commit()
    assert client.get("/api/health/worker").status_code == 503
    assert client.get("/api/health").json()["worker"] == "late"


def test_the_worker_beats_while_it_runs(client, monkeypatch):
    import app.worker as worker

    async def stop_after_one_pass():
        raise SystemExit

    monkeypatch.setattr(worker, "process_outbox", stop_after_one_pass)
    with pytest.raises(SystemExit):
        asyncio.run(worker.loop())
    assert client.get("/api/health/worker").json()["state"] == "ok"


def test_a_late_worker_is_reported_once(client, fresh, monkeypatch):
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    with SessionLocal() as db:
        db.merge(Setting(key=alerts.HEARTBEAT, value=json.dumps({"at": time.time() - 900})))
        db.commit()

    async def two_checks():
        task = asyncio.create_task(alerts.watch_worker(every=0.01))
        await asyncio.sleep(0.1)
        task.cancel()

    asyncio.run(two_checks())
    assert len(fresh) == 1 and "worker_late" in fresh[0][1]


def test_money_running_out_alerts_at_once_and_noise_only_when_it_repeats(fresh, monkeypatch):
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    assert alerts.note("ai_no_balance", "feature=date_line")
    assert not alerts.note("ai_no_balance", "feature=date_line")  # once per half hour
    assert [alerts.note("ai_http_503") for _ in range(5)] == [False, False, False, False, True]
    assert [t for _, t in fresh] == [
        "Soulplex alert (web): ai_no_balance — feature=date_line",
        "Soulplex alert (web): ai_http_503 (5 in 10 min)",
    ]


def test_an_ai_failure_reaches_the_alerts(fresh, monkeypatch):
    from app import ai

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    ai._failed("date_line", "https://router.example.test/v1/chat/completions", "m", "no_balance", "402")
    assert fresh and "ai_no_balance" in fresh[0][1] and "feature=date_line" in fresh[0][1]


def test_alerts_go_only_over_https_and_never_without_an_address(fresh, monkeypatch):
    monkeypatch.delenv("ALERT_WEBHOOK_URL", raising=False)
    assert alerts.note("worker_late")  # logged
    assert fresh == []
    alerts._sent.clear()
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "http://hooks.example.test/x")
    alerts.note("worker_late")
    assert fresh == []


def test_a_failed_date_is_reported_when_failures_repeat(client, login, fresh, monkeypatch):
    import app.worker as worker
    from app.ai import ProviderError
    from ids import seen, uid

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    monkeypatch.setattr(alerts, "REPEATS", 2)

    async def broken(*args):
        raise ProviderError("The model request failed. Details only an operator sees.")

    monkeypatch.setattr(worker, "run_dialogue", broken)
    login("maya")
    for name in ("arjun", "karan"):
        client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid(name)), "venue": "cafe"})
    while asyncio.run(worker.process_one()):
        pass
    assert len(fresh) == 1 and "date_failed" in fresh[0][1] and "ProviderError" in fresh[0][1]
    assert "Maya" not in fresh[0][1] and uid("maya") not in fresh[0][1]


def test_a_crash_is_reported_before_the_worker_exits(client, fresh, monkeypatch):
    import app.worker as worker

    async def crash():
        raise RuntimeError("a member's words could be here")

    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    monkeypatch.setattr(worker, "process_one", crash)
    with pytest.raises(RuntimeError):
        asyncio.run(worker.loop())
    assert [t for _, t in fresh] == ["Soulplex alert (web): worker_crashed — RuntimeError"]
