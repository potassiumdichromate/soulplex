"""The path from sign-up to a mutual match must never dead-end."""

import asyncio

import pytest
from sqlalchemy import select

from app.db import Memory, Participation, Scene, SessionLocal, User
from test_readiness import NEW, allow_dates, approve, pick_face, sign_up, verify_email

STARTER = [
    ("Q01_gender", "woman"), ("A01_vibe", "calm"), ("S02", "travel"), ("A03_weekend", "outdoors"), ("A04_life", "family"),
    ("S01", "warm"), ("Q01_seeking", "men"), ("Q01_distance", "city"), ("Q02", "long_term"), ("Q04", "kindness"), ("Q05", "park"),
]
PROFILE = ("name", "age", "city", "gender", "seeking", "age_min", "age_max", "intent", "contact", "discovery")


def me(client):
    return client.get("/api/me").json()["user"]


def put(client, field, option):
    r = client.put(f"/api/onboarding/answers/{field}", json={"option_ids": [option], "status": "answered", "free_text": "", "mode": "taps"})
    assert r.status_code == 200, r.text


def starter(client):
    assert client.post("/api/onboarding/age", json={"adult": True, "age": 29}).status_code == 200
    for field, option in STARTER:
        put(client, field, option)
    lines = client.post("/api/onboarding/preview").json()["lines"]
    assert client.post("/api/onboarding/preview/approve", json={"lines": lines}).status_code == 200


def ready(client):
    sign_up(client)
    verify_email()
    pick_face(client)
    allow_dates(client)
    assert client.put("/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}}).status_code == 200
    approve()


def profile_body(client):
    user = me(client)
    return {k: user[k] for k in PROFILE}


def seeded_contact():
    with SessionLocal() as db:
        for u in db.scalars(select(User)):
            u.contact = u.contact or "someone@example.invalid"
        db.commit()


def run_date(client):
    r = client.post("/api/agent/explore", json={"count": 1})
    assert r.status_code == 200 and r.json()["started"], r.text
    sid = r.json()["started"][0]["id"]
    asyncio.run(process())
    return sid


async def process():
    from app.worker import process_one

    await process_one()


def accept_both(sid):
    """Both shared their profiles and both chose a private chat."""
    import time

    with SessionLocal() as db:
        for p in db.scalars(select(Participation).where(Participation.scene_id == sid)):
            p.reviewed, p.contribution, p.decision, p.chat_ok = True, "A quiet coffee sounds lovely.", "accept", True
        s = db.get(Scene, sid)
        s.revealed, s.chat = time.time(), "open"
        db.commit()


def teach(client, text, visibility="private", question=None):
    body = {"category": "lifestyle", "content": text, "visibility": visibility}
    if question:
        body["question_id"] = question
    r = client.post("/api/memories", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# 1. starter questions -------------------------------------------------------------------------


def test_answering_the_starter_questions_completes_that_step(client):
    sign_up(client)
    assert me(client)["starter_done"] is False
    starter(client)
    assert me(client)["starter_done"] is True


def test_an_empty_preview_does_not_count_as_answered(client):
    sign_up(client)
    client.post("/api/onboarding/preview")
    assert me(client)["starter_done"] is False


# 2. nothing shareable yet ---------------------------------------------------------------------


def test_a_date_without_shareable_facts_still_happens(client):
    ready(client)
    r = client.post("/api/agent/explore", json={"count": 1}).json()
    assert "mention" in r["message"]  # says why the date will stay light
    asyncio.run(process())
    s = client.get("/api/scenes/" + r["started"][0]["id"]).json()
    assert s["status"] == "completed", s["error"]
    assert s["output"]["dialogue"]
    mine = [e for e in s["output"]["evidence"] if e["owner_id"] == me(client)["id"]]
    assert mine == []  # nothing private leaked in to fill the gap


def _dialogue(monkeypatch, facts, reply_ids, text="So nice to meet you. What made you smile today?"):
    import app.ai as ai

    async def structured(_system, _payload, typ, **_kw):
        return typ(text=text, fact_ids=reply_ids), 1

    async def moderate(_text):
        return None

    monkeypatch.setattr(ai, "structured", structured)
    monkeypatch.setattr(ai, "moderate", moderate)
    a = {"id": "a", "name": "A", "facts": facts}
    b = {"id": "b", "name": "B", "facts": facts}
    return asyncio.run(ai.run_dialogue("cafe", a, b))


def test_model_lines_need_evidence_only_when_there_are_facts(monkeypatch):
    from app.ai import ProviderError

    out, _ = _dialogue(monkeypatch, [], [])
    assert len(out["dialogue"]) == 6  # this model only has one line, so the date ends before it goes round again
    with pytest.raises(ProviderError):  # cites a fact nobody approved
        _dialogue(monkeypatch, [], ["made-up"])
    with pytest.raises(ProviderError):  # has facts, cites none
        _dialogue(monkeypatch, [{"id": "f", "content": "I like tea.", "category": "lifestyle"}], [])


# 3. permissions -------------------------------------------------------------------------------


def test_profile_says_whether_dates_are_allowed(client):
    sign_up(client)
    assert me(client)["dates_allowed"] is False
    client.put("/api/privacy/permissions", json={"grants": {"allow_matching": True}})
    assert me(client)["dates_allowed"] is False  # both are needed
    allow_dates(client)
    assert me(client)["dates_allowed"] is True
    client.post("/api/privacy/revoke")
    assert me(client)["dates_allowed"] is False


# 4. contact -----------------------------------------------------------------------------------


def test_sharing_a_profile_needs_no_contact_and_never_sends_one(client):
    ready(client)
    teach(client, "I like slow mornings and long walks.", "shareable")
    sid = run_date(client)
    with SessionLocal() as db:
        db.get(Scene, sid).venue = "cafe"  # only café dates lead to an introduction
        db.commit()
    body = {"reviewed": True, "contribution": "A quiet coffee sounds lovely.", "decision": "accept", "next_step": "video"}
    r = client.put(f"/api/scenes/{sid}/participation", json=body)
    assert r.status_code == 200, r.text
    assert "contact" not in r.json()
    r = client.put("/api/settings", json={"contact": "  @nia  "})
    assert r.status_code == 200 and r.json()["contact"] == "@nia"
    assert client.put("/api/settings", json={"contact": "x" * 161}).status_code == 422
    assert client.put("/api/settings", json={"auto_accept": False}).json()["contact"] == "@nia"


def test_saving_a_contact_in_settings_keeps_the_date(client):
    ready(client)
    teach(client, "I like slow mornings and long walks.", "shareable")
    sid = run_date(client)
    version = me(client)["memory_version"]
    r = client.put("/api/profile", json={**profile_body(client), "contact": "@nia"})
    assert r.status_code == 200, r.text
    assert r.json()["memory_version"] == version
    assert client.get("/api/scenes/" + sid).json()["stale"] is False


# 5. matches survive ordinary edits ------------------------------------------------------------


@pytest.fixture()
def match(client):
    ready(client)
    fact = teach(client, "I like slow mornings and long walks.", "shareable")
    sid = run_date(client)
    seeded_contact()
    accept_both(sid)
    s = client.get("/api/scenes/" + sid).json()
    assert s["revealed"] and s["chat"] == "open" and not s["stale"], s
    return sid, fact


def is_open(client, sid):
    s = client.get("/api/scenes/" + sid).json()
    return bool(s["revealed"] and s["chat"] == "open" and not s["stale"])


def test_new_facts_and_private_edits_keep_a_match(client, match):
    sid, _fact = match
    other = teach(client, "My ideal Sunday is brunch with friends.", "private", "sunday")
    assert is_open(client, sid)
    teach(client, "My ideal Sunday is a slow morning at home.", "private", "sunday")
    assert is_open(client, sid)
    teach(client, "I love mountains and nature.", "shareable")
    assert is_open(client, sid)
    assert client.delete("/api/memories/" + other["id"]).status_code == 200
    assert is_open(client, sid)
    assert client.get(f"/api/scenes/{sid}/messages").status_code == 200


def test_profile_edits_that_still_fit_keep_a_match(client, match):
    sid, _fact = match
    r = client.put("/api/profile", json={**profile_body(client), "name": "Nia R"})
    assert r.status_code == 200, r.text
    assert is_open(client, sid)


def test_partners_new_fact_keeps_a_match(client, match):
    sid, _fact = match
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        partner = db.get(User, s.b)
        db.add(Memory(user_id=partner.id, category="interests", content="I started pottery.", source_quote="I started pottery.",
                      source_id="owner-written", status="approved", visibility="shareable"))
        partner.memory_version += 1
        db.commit()
    assert is_open(client, sid)


@pytest.mark.parametrize("how", ["private", "edit", "delete"])
def test_withdrawing_something_that_was_shared_outdates_the_recap_but_not_the_chat(client, match, how):
    sid, fact = match
    if how == "delete":
        assert client.delete("/api/memories/" + fact["id"]).status_code == 200
    else:
        content = "I prefer late nights." if how == "edit" else fact["content"]
        r = client.patch("/api/memories/" + fact["id"], json={
            "content": content, "visibility": "private" if how == "private" else "shareable",
            "status": "approved", "expected_version": fact["version"],
        })
        assert r.status_code == 200, r.text
    s = client.get("/api/scenes/" + sid).json()
    assert s["stale"] and s["outdated"] and "contact" not in s and s["output"] == {}
    assert s["chat"] == "open"  # an opened chat has its own state: a correction doesn't close it
    assert client.get(f"/api/scenes/{sid}/messages").status_code == 200


def test_withdrawn_consent_stays_closed_after_opting_back_in(client, match):
    sid, _fact = match
    client.post("/api/privacy/revoke")
    assert client.get("/api/scenes/" + sid).status_code == 404
    allow_dates(client)
    client.put("/api/profile", json={**profile_body(client), "discovery": True})
    s = client.get("/api/scenes/" + sid).json()
    assert s["stale"] and "contact" not in s and s["output"] == {} and s["chat"] == "closed"


def test_a_suspension_stays_closed_but_verifying_does_not_close(client, match):
    sid, _fact = match
    uid = me(client)["id"]

    def operator(**body):
        r = client.post("/api/auth/login", json={"email": "operator@demo.soulplex.local", "password": "fixture-password-ok"})
        client.headers["X-CSRF-Token"] = r.json()["csrf"]
        from operator_proof import prove

        prove(client)
        assert client.patch("/api/admin/users/" + uid, json=body).status_code == 200
        client.post("/api/auth/login", json={"email": NEW["email"], "password": NEW["password"]})

    operator(verified=True, disabled=False)
    assert is_open(client, sid)
    operator(verified=True, disabled=True)
    operator(verified=True, disabled=False)
    s = client.get("/api/scenes/" + sid).json()
    assert s["stale"] and "contact" not in s and s["chat"] == "closed"


def test_answering_a_question_while_a_date_waits_does_not_cancel_it(client):
    ready(client)
    teach(client, "I like slow mornings and long walks.", "shareable")
    sid = client.post("/api/agent/explore", json={"count": 1}).json()["started"][0]["id"]
    teach(client, "My ideal Sunday is brunch with friends.", "private", "sunday")
    asyncio.run(process())
    s = client.get("/api/scenes/" + sid).json()
    assert s["status"] == "completed" and not s["stale"], s


def test_a_fact_withdrawn_mid_date_is_never_published(client, monkeypatch):
    import app.worker as worker
    from provider_stub import run_dialogue

    ready(client)
    fact = teach(client, "I like slow mornings and long walks.", "shareable")
    sid = client.post("/api/agent/explore", json={"count": 1}).json()["started"][0]["id"]

    async def slow(*args):
        out = await run_dialogue(*args)
        with SessionLocal() as db:
            db.get(Memory, fact["id"]).visibility = "private"
            db.commit()
        return out

    monkeypatch.setattr(worker, "run_dialogue", slow)
    asyncio.run(process())
    s = client.get("/api/scenes/" + sid).json()
    assert s["status"] == "failed" and not s["output"]


def test_a_withdrawn_queued_date_never_runs(client):
    ready(client)
    teach(client, "I like slow mornings and long walks.", "shareable")
    sid = client.post("/api/agent/explore", json={"count": 1}).json()["started"][0]["id"]
    client.post("/api/privacy/revoke")
    asyncio.run(process())
    with SessionLocal() as db:
        assert db.get(Scene, sid).status == "failed"


def test_exploring_again_skips_people_with_an_open_date_or_match(client, match):
    sid, _fact = match
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        partner = s.b
    teach(client, "I love mountains and nature.", "shareable")  # a new memory version
    ids = [x["id"] for x in client.post("/api/agent/explore", json={"count": 3}).json()["started"]]
    with SessionLocal() as db:
        assert partner not in [db.get(Scene, i).b for i in ids]


def test_a_new_shared_fact_lets_the_twin_retry_someone_it_passed(client):
    ready(client)
    teach(client, "I like slow mornings and long walks.", "shareable")
    sid = run_date(client)
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        partner = s.b
        for p in db.scalars(select(Participation).where(Participation.scene_id == sid, Participation.user_id == s.a)):
            p.decision = "pass"
        for u in db.scalars(select(User).where(User.id.not_in([s.a, s.b]))):
            u.discovery = False
        db.commit()
    teach(client, "I love mountains and nature.", "shareable")
    started = client.post("/api/agent/explore", json={"count": 3}).json()["started"]
    with SessionLocal() as db:
        assert [db.get(Scene, x["id"]).b for x in started] == [partner]


# 6. distance ----------------------------------------------------------------------------------


def move(city, distance, only=None):
    with SessionLocal() as db:
        for u in db.scalars(select(User).where(User.email != NEW["email"])):
            if u.city == "Dubai" or only == u.city:
                u.city = city
                u.about = {**(u.about or {}), "distance": distance}
        db.commit()


def set_distance(client, value):
    client.post("/api/onboarding/age", json={"adult": True, "age": 29})
    put(client, "Q01_distance", value)


@pytest.mark.parametrize("wide", ["uae", "nearby"])
def test_uae_wide_search_reaches_other_emirates(client, wide):
    ready(client)
    before = len(client.get("/api/candidates").json()["candidates"])
    set_distance(client, wide)
    move("Abu Dhabi", "uae")
    assert len(client.get("/api/candidates").json()["candidates"]) == before > 0
    found = client.get("/api/search").json()
    assert {c["city"] for c in found["matches"] + found["outside"]} == {"Abu Dhabi"}


@pytest.mark.parametrize("mine,theirs", [("city", "uae"), ("uae", "city")])
def test_other_cities_need_both_people(client, mine, theirs):
    ready(client)
    set_distance(client, mine)
    move("Abu Dhabi", theirs)
    assert client.get("/api/candidates").json()["candidates"] == []
    assert client.get("/api/search").json()["hidden"] == 0  # they aren't in reach, so they aren't counted either


def test_wide_search_stays_inside_the_country(client):
    ready(client)
    set_distance(client, "nearby")
    move("Doha", "nearby")
    assert client.get("/api/candidates").json()["candidates"] == []


# 7. settings after "Everyone" -----------------------------------------------------------------


def test_settings_save_after_choosing_everyone(client):
    sign_up(client)
    client.post("/api/onboarding/age", json={"adult": True, "age": 29})
    put(client, "Q01_seeking", "any")
    body = profile_body(client)
    assert len(body["seeking"]) == 5
    r = client.put("/api/profile", json=body)
    assert r.status_code == 200, r.text
    r = client.put("/api/profile", json={**body, "gender": "prefer_not"})
    assert r.status_code == 200 and r.json()["gender"] == "prefer_not", r.text
    assert client.put("/api/profile", json={**body, "gender": "anything"}).status_code == 422


def test_resaving_the_profile_does_not_reshare_a_withdrawn_fact(client):
    ready(client)
    about = {"diet": "vegetarian", "drinking": "no"}
    assert client.put("/api/about", json=about).status_code == 200
    fact = next(m for m in client.get("/api/memories").json() if m["source_id"] == "about:diet")
    body = {"content": fact["content"], "visibility": "private", "status": "approved", "expected_version": fact["version"]}
    assert client.patch("/api/memories/" + fact["id"], json=body).status_code == 200
    assert client.put("/api/about", json={**about, "sleep": "night_owl"}).status_code == 200
    seen = {m["source_id"]: m["visibility"] for m in client.get("/api/memories").json()}
    assert seen["about:diet"] == "private" and seen["about:drinking"] == "private" and seen["about:sleep"] == "private"


def test_upgrade_keeps_dates_that_were_already_out_of_date_closed(client, match):
    from app.db import SCHEMA, SchemaVersion, engine, init_db
    from sqlalchemy import update

    sid, _fact = match
    other = run_date(client)
    with SessionLocal() as db:
        old, fresh = db.get(Scene, sid), db.get(Scene, other)
        old.a_version -= 1  # how an outdated date looked before the upgrade
        assert fresh.a_version == db.get(User, fresh.a).memory_version
        db.commit()
    assert is_open(client, sid)  # its facts are unchanged, so only the upgrade can tell
    with engine.begin() as conn:
        conn.execute(update(SchemaVersion).values(version=10))
    init_db()
    with engine.begin() as conn:
        assert conn.scalar(select(SchemaVersion.version)) == SCHEMA == 14
    assert client.get("/api/scenes/" + sid).json()["stale"] is True
    assert client.get("/api/scenes/" + other).json()["stale"] is False
