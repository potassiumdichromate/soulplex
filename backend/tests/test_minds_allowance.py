"""Dates that Hello Minds speak on Soulplex's account cost Cognition, which the token allowance doesn't see. They have
a daily allowance of their own, so the free pilot's Minds spending has a ceiling too."""

import pytest

import app.worker as worker
from app import alerts, usage
from app.db import SessionLocal
from test_audit import REAL_DIALOGUE, date, finish, person, two_minds  # noqa: F401  (two_minds is a fixture)
from test_minds import fake  # noqa: F401  (a fixture)


def another_date():
    with SessionLocal() as db:
        return date(db, person(db, "maya"), person(db, "arjun"), "queued")


def model_when_no_mind(monkeypatch):
    async def dialogue(venue, a, b, scene_id=""):
        if a["mind_id"]:
            return await REAL_DIALOGUE(venue, a, b, scene_id)
        from provider_stub import run_dialogue

        return await run_dialogue(venue, a, b, scene_id)

    monkeypatch.setattr(worker, "run_dialogue", dialogue)


def test_minds_dates_stop_at_the_daily_allowance_and_the_model_takes_over(two_minds, monkeypatch):
    monkeypatch.setenv("MINDS_DAILY_DATE_LIMIT", "1")
    noted = []
    monkeypatch.setattr(alerts, "note", lambda kind, detail="": noted.append(kind))
    model_when_no_mind(monkeypatch)
    first = finish(two_minds.sid)
    assert first.status == "completed" and first.output["engine"] == "hellominds"
    assert usage.minds_dates_today() == 1
    second = finish(another_date())
    assert second.status == "completed" and second.output["engine"] == "model"
    assert "allowance was used up" in second.output["engine_note"]
    assert "minds_over_daily_allowance" in noted
    assert usage.minds_dates_today() == 1  # the model's date took nothing from it


def test_without_a_model_a_date_past_the_allowance_waits_for_tomorrow(two_minds, monkeypatch):
    monkeypatch.setenv("MINDS_DAILY_DATE_LIMIT", "1")
    assert usage.take_minds_date()  # today's one is gone
    monkeypatch.delenv("AI_MODEL")
    s = finish(two_minds.sid)
    assert s.status == "failed" and "free pilot allowance for Hello Minds dates" in s.error


def test_the_pilot_numbers_show_minds_dates_against_the_limit(client, login, monkeypatch):
    from operator_proof import prove

    monkeypatch.setenv("MINDS_DAILY_DATE_LIMIT", "40")
    assert usage.take_minds_date() and usage.take_minds_date()
    login("operator")
    prove(client)
    r = client.get("/api/admin/analytics")
    assert r.status_code == 200
    assert r.json()["ai_cost"]["minds_dates_today"] == {"used": 2, "limit": 40}


@pytest.mark.parametrize("value", ["0", "-1", "lots", "100001"])
def test_production_needs_a_real_minds_allowance(monkeypatch, value):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("MINDS_DAILY_DATE_LIMIT", value)
    with pytest.raises(RuntimeError, match="MINDS_DAILY_DATE_LIMIT"):
        usage.require_limit()


def test_unset_means_the_default(monkeypatch):
    monkeypatch.delenv("MINDS_DAILY_DATE_LIMIT", raising=False)
    monkeypatch.setenv("APP_ENV", "production")
    usage.require_limit()
    assert usage.configured_minds_limit() == usage.DEFAULT_MINDS_DATES
