"""Checks against disposable members. These do not measure live twin fidelity."""

import asyncio
from types import SimpleNamespace as NS
from sqlalchemy import select

from app.db import SessionLocal, User, Memory
from app.domain import actor_data, age_fits, AGE_BANDS, VOICE
from app.studio import review_counts
from app.worker import process_one
from ids import uid, seen


def test_age_limits_never_split_a_cohort():
    assert [x for lo, hi in AGE_BANDS for x in range(lo, hi + 1)] == list(
        range(18, 101)
    )
    for lo, hi in AGE_BANDS:
        assert hi - lo >= 2
        for cut in range(18, 101):
            for owner in (NS(age_min=18, age_max=cut), NS(age_min=cut, age_max=100)):
                assert {age_fits(owner, NS(age=age)) for age in range(lo, hi + 1)} == {
                    owner.age_min <= lo and hi <= owner.age_max
                }


def test_private_filters_cannot_change_search(client, login):
    login()
    base = client.get("/api/search").json()
    assert base["matches"]
    for f in (
        {"age_min": 31, "age_max": 31},
        {"age_min": 99},
        {"diet": "veg"},
        {"family_plans": "want"},
        {"religion": "hindu"},
    ):
        assert client.get("/api/search", params=f).json() == base


def test_search_uses_only_current_approved_details(client, login):
    login("arjun")
    needle = "amberwindmill"
    about = {"prompts": [{"id": "sunday", "answer": "A walk by the " + needle}]}
    assert client.put("/api/about", json=about).status_code == 200
    fact = next(
        m
        for m in client.get("/api/memories").json()
        if m["source_id"] == "about:prompt:sunday"
    )
    assert fact["visibility"] == "private"

    def check(found):
        login("maya")
        data = client.get("/api/search", params={"q": needle}).json()
        assert (
            seen(uid("maya"), uid("arjun"))
            in [c["id"] for c in data["matches"] + data["outside"]]
        ) == found
        login("arjun")

    check(False)
    for scope in ["shareable", "private", "shareable"]:
        r = client.patch(
            "/api/memories/" + fact["id"],
            json={
                "status": "approved",
                "content": fact["content"],
                "expected_version": fact["version"],
                "visibility": scope,
            },
        )
        assert r.status_code == 200, r.text
        fact = r.json()
        check(scope == "shareable")
    assert (
        client.put(
            "/api/privacy/permissions",
            json={"grants": {"allow_shareable_facts": False}},
        ).status_code
        == 200
    )
    check(False)


def test_identifying_legacy_detail_not_searchable(client, login):
    login("maya")
    with SessionLocal() as db:
        db.add(
            Memory(
                user_id=uid("arjun"),
                content="I work at Lemonwharf in Dubai",
                visibility="shareable",
                status="approved",
                category="values",
                source_id="legacy",
                source_quote="",
            )
        )
        db.commit()
    data = client.get("/api/search?q=Lemonwharf").json()
    assert not data["matches"] + data["outside"]


def test_review_is_private_and_voice_change_is_separate(client, login):
    maya = login("maya")
    arjun = uid("arjun")
    sid = client.post(
        "/api/scenes", json={"partner_id": seen(maya["id"], arjun), "venue": "cafe"}
    ).json()["id"]
    asyncio.run(process_one())
    url = "/api/scenes/" + sid
    data = client.get(url).json()
    lines = data["output"]["dialogue"]
    mine = next(i for i, m in enumerate(lines) if m["speaker_id"] == maya["id"])
    other = next(i for i, m in enumerate(lines) if m["speaker_id"] != maya["id"])
    form = {
        "rating": "somewhat",
        "line": mine,
        "answers": {"boundaries": "yes", "trust": "unsure"},
    }
    for bad in [{"line": other}, {"line": 999}, {"answers": {"bad": "yes"}}]:
        assert (
            client.post(url + "/representation", json={**form, **bad}).status_code
            == 422
        )
    for _ in range(2):
        assert client.post(url + "/representation", json=form).status_code == 200
    assert client.get("/api/insights").json()["feedback"]["responses"] == 0
    assert not client.get("/api/me").json()["user"]["studio"].get("voice_adjustment")

    def change(v, prev):
        return client.put("/api/twin/voice", json={"voice": v, "previous": prev})

    assert change("direct", "").status_code == 200
    assert change("playful", "").status_code == 409
    assert change("anything", "direct").status_code == 422
    with SessionLocal() as db:
        data = actor_data(db, db.get(User, maya["id"]))
        assert VOICE["direct"] in data["style"]
        assert "review_version" not in str(data) and "unsure" not in str(data)
    for key in ("arjun", "maya"):
        login(key)
        r = client.put(
            url + "/participation", json={"reviewed": True, "decision": "accept"}
        )
        assert r.status_code == 200, r.text
    res = client.post(
        url + "/feedback", json={"met": True, "represented_accurately": True}
    )
    assert res.status_code == 200, res.text
    assert client.get(url).json()["mine"]["feedback"]["answers"] == form["answers"]
    assert change("", "direct").status_code == 200
    login("arjun")
    assert "review_version" not in client.get(url).text
    login("priya")
    assert client.post(url + "/representation", json=form).status_code == 404


def test_first_replay_counts_keep_nonresponses_and_separate_fallback():
    members = [NS(id=k, disabled=False, email=k + "@example.invalid") for k in "ab"]
    dates = [
        NS(
            id=i,
            created=i,
            a="a",
            b="b",
            model="hellominds",
            output={"engine": "hellominds" if i < 2 else "model", "dialogue": [1]},
        )
        for i in range(3)
    ]
    parts = [
        NS(
            scene_id=i,
            user_id=k,
            feedback={"represented": "yes", "review_version": 1} if i else {},
        )
        for i in range(3)
        for k in "ab"
    ]
    results = review_counts(members, dates, parts)
    assert (
        results["hellominds"]["first_dates"] == 2
        and results["hellominds"]["reviewed"] == 0
    )
    assert results["other"]["represented"]["yes"] == 2


def test_legacy_about_upgrade_only_once_and_preserves_explicit_approval(client, login):
    from app.db import Setting
    from app.profile_upgrade import MARKER, protect_legacy_facts

    login("maya")
    with SessionLocal() as db:
        # Restore a pre-upgrade fixture. No server marker in an old database.
        db.delete(db.get(Setting, MARKER))
        db.flush()
        facts = list(
            db.scalars(
                select(Memory).where(
                    Memory.user_id == uid("maya"), Memory.source_id.like("about:%")
                )
            )
        )
        old, explicit = facts[:2]
        explicit.version = 2
        db.flush()
        assert protect_legacy_facts(db) > 0
        assert old.visibility == "private" and explicit.visibility == "shareable"
        db.commit()
        old.visibility = "shareable"
        db.commit()
        assert protect_legacy_facts(db) == 0
        assert old.visibility == "shareable"


def test_illustration_pilot(client, login, monkeypatch):
    login()
    monkeypatch.setenv("ALLOW_PHOTO_UPLOADS", "0")
    assert client.get("/api/me").json()["user"]["photo_uploads"] is False
    assert client.put("/api/face", json={"kind": "photo", "photo": "invalid"}).status_code == 403
    assert client.put("/api/face", json={"kind": "illustrated", "spec": {}}).status_code == 200


def test_photo_production_default(monkeypatch):
    from app.domain import photo_uploads_enabled
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ALLOW_PHOTO_UPLOADS", raising=False)
    assert not photo_uploads_enabled()
    monkeypatch.setenv("ALLOW_PHOTO_UPLOADS", "1")
    assert photo_uploads_enabled()
