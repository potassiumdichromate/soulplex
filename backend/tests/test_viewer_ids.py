"""Members never see each other's internal ids. Each viewer gets their own stable id for each person, which only that
viewer can use, so two members can't compare notes to learn they met the same person."""

import asyncio
import json

from sqlalchemy import select

from app.db import Memory, SessionLocal
from app.handles import resolve, seen_by
from app.worker import process_one
from ids import real, seen, uid


def drain():
    while asyncio.run(process_one()):
        pass


def cards(client):
    return {c["id"] for c in client.get("/api/candidates").json()["candidates"]}


def raw_ids():
    """Every member's internal id and every fact's id."""
    with SessionLocal() as db:
        from app.db import User

        return set(db.scalars(select(User.id))) | set(db.scalars(select(Memory.id)))


def leaked(text, own):
    return {i for i in raw_ids() - own if i in text}


def test_two_members_see_different_ids_for_the_same_person(client, login):
    login("maya")
    for_maya = cards(client)
    login("sara")
    for_sara = cards(client)
    both = {real(uid("maya"), x) for x in for_maya} & {real(uid("sara"), x) for x in for_sara}
    assert both, "the seeded members should share at least one match"
    for person in both:
        assert seen(uid("maya"), person) in for_maya and seen(uid("sara"), person) in for_sara
        assert seen(uid("maya"), person) != seen(uid("sara"), person)
    assert not both & (for_maya | for_sara)
    # Stable: the same person keeps the same id for the same viewer.
    login("maya")
    assert cards(client) == for_maya


def test_an_id_works_only_for_the_member_it_was_made_for(client, login):
    karan_for_arjun = seen(uid("arjun"), uid("karan"))
    login("maya")
    assert client.post("/api/scenes", json={"partner_id": karan_for_arjun, "venue": "cafe"}).status_code == 409
    assert client.post("/api/scenes", json={"partner_id": uid("karan"), "venue": "cafe"}).status_code == 409
    assert client.post("/api/blocks/" + karan_for_arjun).status_code == 404
    assert client.post("/api/blocks/" + uid("karan")).status_code == 404
    report = {"target_id": karan_for_arjun, "reason": "Someone else's id must not reach anyone."}
    assert client.post("/api/reports", json=report).status_code == 404
    # A changed character is refused too.
    mine = seen(uid("maya"), uid("karan"))
    tampered = mine[:-2] + ("A" if mine[-2] != "A" else "B") + mine[-1]
    assert resolve(uid("maya"), tampered) is None and resolve(uid("maya"), mine) == uid("karan")
    assert client.post("/api/blocks/" + tampered).status_code == 404
    assert client.post("/api/scenes", json={"partner_id": mine, "venue": "cafe"}).status_code == 200


def test_a_date_and_everything_around_it_shows_no_one_elses_internal_ids(client, login):
    maya = login("maya")
    sid = client.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    with SessionLocal() as db:
        own = {maya["id"]} | set(db.scalars(select(Memory.id).where(Memory.user_id == maya["id"])))
    s = client.get(f"/api/scenes/{sid}").json()
    assert s["status"] == "completed"
    them = s["partner"]["id"]
    assert them == seen(uid("maya"), uid("arjun"))
    lines = s["output"]["dialogue"]
    assert {l["speaker_id"] for l in lines} == {maya["id"], them}  # the apps tell the two sides apart this way
    evidence = {e["id"] for e in s["output"]["evidence"]}
    assert {e["owner_id"] for e in s["output"]["evidence"]} <= {maya["id"], them}
    assert {f for l in lines for f in l["fact_ids"]} <= evidence  # cited facts still point at what was shared
    for path in (f"/api/scenes/{sid}", "/api/dates", "/api/insights", "/api/candidates", "/api/search", "/api/export"):
        assert not leaked(client.get(path).text, own), path
    # Arjun sees Maya under an id of his own, not hers.
    login("arjun")
    other = client.get(f"/api/scenes/{sid}").json()
    assert other["partner"]["id"] == seen(uid("arjun"), maya["id"]) != maya["id"]
    assert maya["id"] not in json.dumps(other)


def test_blocking_and_reporting_use_the_id_the_member_was_given(client, login):
    login("maya")
    arjun = seen(uid("maya"), uid("arjun"))
    assert client.post("/api/reports", json={"target_id": arjun, "reason": "Checking reports by the id I see."}).status_code == 200
    assert client.post("/api/blocks/" + arjun).status_code == 200
    assert arjun not in cards(client)
    export = client.get("/api/export").json()
    assert export["blocked"] == [arjun] and export["reports_you_made"][0]["about"] == arjun
    from app.db import Block, Report

    with SessionLocal() as db:
        assert db.scalar(select(Block.target)) == uid("arjun") and db.scalar(select(Report.target)) == uid("arjun")


def test_sending_the_twin_out_never_names_anyone(client, login):
    login("maya")
    r = client.post("/api/agent/explore", json={"count": 3})
    assert r.status_code == 200, r.text
    started = r.json()["started"]
    assert started
    with SessionLocal() as db:
        from app.db import User

        names = {n for full in db.scalars(select(User.name)) for n in full.split()}
    assert not any(word in names for x in started for word in x["partner"].split())


def test_ids_are_short_and_unrelated_across_kinds(client):
    viewer, target = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    member, fact = seen_by(viewer, target), seen_by(viewer, target, "fact")
    assert member.startswith("m_") and fact.startswith("f_") and len(member) <= 48
    assert resolve(viewer, fact) is None and resolve(viewer, member) == target
    assert seen_by(viewer, viewer) == viewer and resolve(viewer, None) is None and resolve(viewer, "m_" + "x" * 300) is None
