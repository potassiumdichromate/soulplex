"""Pilot analytics: counts and rates an operator can share, with nothing that points at a person."""

import asyncio
import json

from sqlalchemy import select

from app.db import SessionLocal, User
from app.worker import process_one
from ids import seen, uid


def drain():
    while asyncio.run(process_one()):
        pass


def test_the_funnel_from_a_date_to_a_chat(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("karan")), "venue": "walk"})
    drain()
    for who in ("maya", "arjun"):
        login(who)
        assert client.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"}).status_code == 200
    for who in ("arjun", "maya"):
        login(who)
        client.post(f"/api/scenes/{sid}/chat", json={"start": True})
    client.post(f"/api/scenes/{sid}/messages", json={"text": "Hello from the café"})
    login("arjun")
    client.post(f"/api/scenes/{sid}/messages", json={"text": "Hello back"})

    login("operator")
    r = client.get("/api/admin/analytics?days=30").json()
    assert r["dates"]["requested"] == 2 and r["dates"]["completed"] == 2 and r["dates"]["completion_rate"] == 100
    assert r["dates"]["completed_by_type"] == {"cafe": 1, "walk": 1}
    assert r["introductions"] == {"cafe_dates": 1, "someone_said_yes": 1, "both_shared_profiles": 1, "rate_both_shared": 100}
    assert r["chat"] == {"both_shared_profiles": 1, "chat_opened": 1, "both_wrote": 1, "rate_opened": 100, "rate_both_wrote": 100}
    assert r["onboarding"]["signed_up"] >= 10 and r["onboarding"]["went_on_a_date"] == 3
    assert r["active_members"]["today"] == 2  # Maya and Arjun; Karan was only invited
    assert r["retention"][-1]["joined"] >= 10 and "ai_cost" in r


def test_nothing_in_it_points_at_a_person(client, login):
    login("maya")
    client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"})
    drain()
    login("operator")
    text = json.dumps(client.get("/api/admin/analytics").json())
    with SessionLocal() as db:
        people = db.execute(select(User.id, User.name, User.email, User.city)).all()
    for person in people:
        for value in person:
            assert value not in text


def test_only_operators_who_passed_the_two_step_check_see_it(client, login):
    login("maya")
    assert client.get("/api/admin/analytics").status_code == 403
    client.cookies.clear()
    r = client.post("/api/auth/login", json={"email": "operator@demo.soulplex.local", "password": "fixture-password-ok"})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    assert client.get("/api/admin/analytics").json()["detail"] == "two_step_required"
