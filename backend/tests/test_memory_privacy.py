"""What someone shares must not say who they are, and a withdrawn detail must not come back with an old date."""

import asyncio
import json
from types import SimpleNamespace as NS

import pytest
from sqlalchemy import select

from app.ai import private_detail
from app.db import Memory, Scene, SessionLocal, User
from app.domain import actor_data
from app.studio import shareable_text
from app.worker import process_one
from ids import seen, uid

ANYONE = NS(name="Test Person", about={})


@pytest.mark.parametrize("text", [
    "I work at X in Y", "I work for Northwind Labs", "A nurse at City Hospital", "My employer is Example Health",
    "I live in Dubai Marina", "My neighbourhood is Jumeirah", "My neighborhood: Al Quoz", "Based in Business Bay",
    "My Instagram is maya_2", "Reach me on Telegram: example.test", "my handle is @xy", "Find me ＠maya.rao",
    "I work\u200b at Example Co", "My apartment is in JVC", "my office is in DIFC", "my name is Maya Kapoor",
    "I'm a nurse at Cleveland Clinic Abu Dhabi", "im a nurse at cleveland clinic", "I train at Fitness First JLT every morning",
    "I grew up in a small town called Alwar", "my dad runs the Sharma Jewellers shop", "my sister Priya is a doctor",
    "I'm a cardiologist at the only private hospital in Ras Al Khaimah", "DM me on insta", "add me on snapchat",
    "I graduated from Manipal University", "I am a teacher at Gems Modern Academy", "I play cricket with Desert Lions",
    "I'm called Maya", "Emirates NBD Bank pays my rent",
    "I moved to JVC last year", "I live in Dubai Hills", "I live in Dubai near the canal", "I work at an Emirates NBD branch",
])
def test_identifying_details_are_caught(text):
    assert private_detail(text, ANYONE)


@pytest.mark.parametrize("text", [
    "I enjoy neighbourhood walks.", "I work as a nurse.", "I work at home.", "I work at my own pace.",
    "I live in the moment.", "I love Instagram photos of old cafés.", "I love a quiet café in the city.",
    "I work out at the gym.", "I work in design", "I work at a startup.", "I'm a nurse at a hospital",
    "I love hiking and quiet mornings", "I play padel at weekends", "I train at a gym near the beach",
    "My sister is my best friend.", "I work at night", "I moved for love.", "I moved to Dubai for work and enjoy building a community here.", "I live in Dubai.",
    "I'm based in Abu Dhabi and love it", "I moved to the UAE last year", "I love walking by the water at sunset.",
    "My mum is a great cook", "I like Italian food and French films.", "I teach for fun.", "I want to travel to Japan.",
    "I value honesty at home.", "Following my friends on a hike is my idea of fun.", "I love Sunday mornings.",
])
def test_ordinary_details_are_fine(text):
    assert not private_detail(text, ANYONE)


def date(client, login):
    login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    while asyncio.run(process_one()):
        pass
    return "/api/scenes/" + sid


def share(client, text, scope="shareable"):
    return client.post("/api/memories", json={"category": "backstory", "content": text, "visibility": scope})


def patch(client, fact, **change):
    body = {"content": fact["content"], "status": "approved", "visibility": fact["visibility"], **change}
    return client.patch("/api/memories/" + fact["id"], json={**body, "expected_version": fact["version"]})


def test_sharing_is_refused_but_a_private_note_is_kept(client, login):
    login("maya")
    text = "I'm a nurse at Cleveland Clinic Abu Dhabi"
    refused = share(client, text)
    assert refused.status_code == 422 and text not in refused.text
    fact = share(client, text, "private").json()
    assert patch(client, fact, visibility="shareable").status_code == 422
    assert patch(client, fact, visibility="shareable", content="I work as a nurse.").status_code == 200


def test_a_detail_saved_by_an_earlier_version_goes_nowhere(client, login):
    secret = "A nurse at City Hospital"
    path = date(client, login)
    with SessionLocal() as db:
        maya = db.get(User, uid("maya"))
        db.add(Memory(user_id=maya.id, category="backstory", content=secret, source_quote=secret, source_id="legacy",
                      visibility="shareable", status="approved"))
        db.commit()
        assert secret not in json.dumps(actor_data(db, maya)) and secret not in shareable_text(db, maya.id)
    assert next(m for m in client.get("/api/memories").json() if m["content"] == secret)["held"]
    login("arjun")
    assert "City Hospital" not in client.get("/api/search", params={"q": "Hospital"}).text
    # An old conversation that already quoted it is closed too.
    with SessionLocal() as db:
        scene = db.get(Scene, path.rsplit("/", 1)[1])
        scene.output = {**scene.output, "evidence": [{"content": secret, "owner_id": uid("maya"), "id": "old"}]}
        db.commit()
    view = client.get(path).json()
    assert view["stale"] and not view["output"]


@pytest.mark.parametrize("how", ["reword", "hide", "delete", "studio", "about"])
def test_a_withdrawn_detail_never_revives_an_old_date(client, login, how):
    login("maya")
    if how == "studio":
        def put(option):
            assert client.put("/api/onboarding/answers/A03_weekend", json={"option_ids": [option]}).status_code == 200
        def scope(value):
            body = {"field_id": "A03_weekend", "permission_scope": value}
            assert client.put("/api/onboarding/facts/A03_weekend", json=body).status_code == 200
        put("friends"), scope("shareable")
        path = date(client, login)
        put("outdoors")
        put("friends"), scope("shareable")
    elif how == "about":
        original = client.get("/api/me").json()["user"]["about"]
        path = date(client, login)
        assert client.put("/api/about", json={"prompts": []}).status_code == 200
        assert client.put("/api/about", json=original).status_code == 200
        for m in client.get("/api/memories").json():
            if m["source_id"].startswith("about:"):
                assert patch(client, m, visibility="shareable").status_code == 200
    else:
        fact = share(client, "I love slow Sunday breakfasts.").json()
        path = date(client, login)
        with SessionLocal() as db:
            said = db.get(Scene, path.rsplit("/", 1)[1]).output["evidence"]
        assert any(e["content"] == fact["content"] for e in said)
        if how == "delete":
            assert client.delete("/api/memories/" + fact["id"]).status_code == 200
        else:
            change = {"content": "I love quick breakfasts."} if how == "reword" else {"visibility": "private"}
            assert patch(client, fact, **change).status_code == 200
        assert share(client, "I love slow Sunday breakfasts.").status_code == 200
    for who in ("maya", "arjun"):
        login(who)
        view = client.get(path).json()
        assert view["stale"] and not view["output"], who


def test_adding_something_new_keeps_the_date(client, login):
    path = date(client, login)
    assert share(client, "I love board games.").status_code == 200
    assert client.get(path).json()["output"]


def test_twins_start_with_coffee_because_only_that_can_lead_somewhere(client, login):
    login("maya")
    body = {"partner_id": seen(uid("maya"), uid("arjun")), "venue": "auto"}
    first = client.post("/api/scenes", json=body).json()["id"]
    assert client.get("/api/scenes/" + first).json()["venue"] == "cafe"
    assert client.post("/api/agent/explore", json={"count": 3}).json()["started"]
    assert {s["venue"] for s in client.get("/api/scenes").json()} == {"cafe"}


def test_asking_twice_is_one_date_and_a_later_one_can_go_elsewhere(client, login):
    path = date(client, login)
    body = {"partner_id": seen(uid("maya"), uid("arjun")), "venue": "auto"}
    assert client.post("/api/scenes", json=body).json()["id"] == path.rsplit("/", 1)[1]
    assert share(client, "I love board games.").status_code == 200
    other = client.post("/api/scenes", json=body).json()["id"]
    assert client.get("/api/scenes/" + other).json()["venue"] != "cafe"
