"""Reading rows together changes how many queries a list takes, never what it shows."""

import asyncio

import pytest
from sqlalchemy import delete, event, select

import app.readahead as readahead
from app.handles import resolve
from app.db import Block, ConsentRecord, Memory, Participation, Scene, SessionLocal, User, engine
from app.worker import process_one

LISTS = ("/api/candidates", "/api/scenes", "/api/dates")


def both_ways(client, monkeypatch):
    """Every list as it is served, and again with each row looked up one at a time."""
    together = [client.get(p).json() for p in LISTS]
    with monkeypatch.context() as m:
        m.setattr(readahead, "people", lambda *a: None)
        m.setattr(readahead, "scenes", lambda db, u, rows: list(rows))
        one_by_one = [client.get(p).json() for p in LISTS]
    assert together == one_by_one
    return together


@pytest.fixture
def dated(client, login):
    login("maya")
    seen = client.get("/api/candidates").json()["candidates"]
    assert len(seen) >= 2, "the seed should give Maya people to meet"
    for c in seen[:3]:
        r = client.post("/api/scenes", json={"partner_id": c["id"], "venue": "cafe"})
        assert r.status_code == 200, r.text
    with SessionLocal() as db:  # as if each had accepted
        for s in db.scalars(select(Scene).where(Scene.status == "invited")):
            s.status = "queued"
        db.commit()
    while asyncio.run(process_one()):
        pass
    return [c["id"] for c in seen]


def test_the_same_answers_with_far_fewer_queries(client, dated, monkeypatch):
    candidates, scenes, dates = both_ways(client, monkeypatch)
    assert candidates["candidates"] and scenes and dates["items"]
    count = []
    listener = lambda *a: count.append(1)  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        for path in LISTS:
            count.clear()
            client.get(path)
            assert len(count) <= 16, (path, len(count))
    finally:
        event.remove(engine, "before_cursor_execute", listener)


@pytest.mark.parametrize("change", ["they block me", "I block them", "matching off", "sharing off", "fact private", "suspended", "not approved"])
def test_a_change_shows_at_once(client, dated, monkeypatch, change):
    shown_as = dated[0]  # members see each other under ids of their own
    with SessionLocal() as db:
        me = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        target = resolve(me.id, shown_as)
    before = both_ways(client, monkeypatch)
    with SessionLocal() as db:
        me = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        them = db.get(User, target)
        if change == "they block me":
            db.add(Block(owner=target, target=me.id))
        elif change == "I block them":
            db.add(Block(owner=me.id, target=target))
        elif change in ("matching off", "sharing off"):
            purpose = "allow_matching" if change == "matching off" else "allow_shareable_facts"
            row = db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == target, ConsentRecord.purpose == purpose))
            if row is None:
                pytest.skip("the seed gives this person no such row")
            row.granted = False
        elif change == "fact private":
            for m in db.scalars(select(Memory).where(Memory.user_id == target)):
                m.visibility = "private"
        elif change == "suspended":
            them.disabled = True
        else:
            them.verified = False
        db.commit()
    after = both_ways(client, monkeypatch)
    shown = [[c["id"] for c in after[0]["candidates"]], [s["partner"]["id"] for s in after[1]]]
    if change in ("sharing off", "fact private"):
        card = next(c for c in after[0]["candidates"] if c["id"] == shown_as)
        assert card["traits"] == 0 and card["preview"] == []
        assert next(c for c in before[0]["candidates"] if c["id"] == shown_as)["traits"] > 0
    else:
        assert all(shown_as not in ids for ids in shown)


def test_a_date_erased_while_the_list_is_read_is_left_out(client, dated):
    """The other person deletes their account after the list read the date, but before it read who was on it."""
    sid = client.get("/api/scenes").json()[0]["id"]
    with SessionLocal() as db:
        db.execute(delete(Participation).where(Participation.scene_id == sid))
        db.commit()
    for path in ("/api/scenes", "/api/dates"):
        r = client.get(path)
        assert r.status_code == 200 and len(dated) > 1 and sid not in r.text and "partner" in r.text
    assert client.get("/api/scenes/" + sid).status_code == 404
