"""Mobile Studio uses existing session, privacy and matching controls."""

import pytest


def put(client, **kw):
    return client.put("/api/onboarding/page", json={"step": "story", **kw})


def answer(key):
    return {"option_ids": [key]}


def test_page_commits_answers_and_resume_together(client, login):
    login("maya")
    before = client.get("/api/onboarding").json()
    bad = put(client, answers={"S01": answer("direct"), "S02": answer("invalid")})
    assert bad.status_code == 422
    after = client.get("/api/onboarding").json()
    assert after["answers"] == before["answers"] and after["studio"] == before["studio"]
    assert put(client, age=17).status_code == 422
    assert put(client, age=22.7).status_code == 422
    data = {"S01": answer("playful"), "S02": answer("films")}
    ok = put(client, answers=data)
    assert ok.status_code == 200, ok.text
    assert put(client, answers=data).json()["answers"] == ok.json()["answers"]
    assert client.get("/api/onboarding").json()["studio"]["step"] == "story"


def test_changed_answer_drops_permission_and_old_memory(client, login):
    login("maya")
    put(client, answers={"S01": answer("direct")})
    original = client.post("/api/onboarding/preview").json()["lines"]
    assert (
        client.post(
            "/api/onboarding/preview/approve", json={"lines": original}
        ).status_code
        == 200
    )
    client.put(
        "/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}}
    )
    fact = client.put(
        "/api/onboarding/facts/S01",
        json={"field_id": "S01", "permission_scope": "shareable"},
    )
    assert fact.status_code == 200, fact.text
    changed = put(client, answers={"S01": answer("warm")})
    assert changed.json()["answers"][0]["permission_scope"] == "private"
    from app.db import SessionLocal, User
    from app.domain import memories
    from sqlalchemy import select

    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        assert not any(
            "direct and clear" in m.content.lower() for m in memories(db, user.id)
        )


def test_custom_answer_is_private_and_skipped_filter_clears(client, login):
    login("maya")
    assert (
        put(
            client,
            answers={
                "S02": {"option_ids": ["other"], "free_text": "I work at X in Y"},
                "H04_diet": answer("vegan"),
            },
        ).status_code
        == 200
    )
    client.put(
        "/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}}
    )
    assert (
        client.put(
            "/api/onboarding/facts/S02",
            json={"field_id": "S02", "permission_scope": "shareable"},
        ).status_code
        == 422
    )
    assert put(client, answers={"H04_diet": {"status": "skipped"}}).status_code == 200
    from app.db import SessionLocal, User
    from sqlalchemy import select

    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        assert "diet" not in u.about.get("studio_habits", {})


@pytest.mark.parametrize(
    "text", ["I work at X in Y", "I live in Marina", "Ask me on Instagram: myname"]
)
def test_identifying_text_cannot_enter_a_date(client, login, text):
    login("maya")
    client.put(
        "/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}}
    )
    assert (
        client.post(
            "/api/memories",
            json={"category": "values", "visibility": "shareable", "content": text},
        ).status_code
        == 422
    )
    from app.db import SessionLocal, User, Memory
    from app.domain import memories
    from app.studio import shareable_text
    from sqlalchemy import select

    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        db.add(
            Memory(
                user_id=u.id,
                source_id="legacy",
                category="values",
                visibility="shareable",
                status="approved",
                content=text,
                source_quote=text,
            )
        )
        db.flush()
        assert text not in shareable_text(db, u.id)
        assert text not in [m.content for m in memories(db, u.id, True)]


def test_choices_roll_back_with_invalid_fact_and_reject_stale_permission(client, login):
    login("maya")
    initial = client.get("/api/onboarding").json()["consents"]
    row = put(client, answers={"S02": answer("travel")}).json()["answers"][0]
    toggle = "allow_research_feedback"
    change = {
        "previous": initial,
        "grants": {toggle: not initial.get(toggle, False)},
        "facts": {"S02": {"scope": "invalid", "version": row["answer_version"]}},
    }
    assert client.put("/api/onboarding/choices", json=change).status_code == 422
    assert client.get("/api/onboarding").json()["consents"] == initial
    change["facts"]["S02"]["scope"] = "twin"
    assert client.put("/api/onboarding/choices", json=change).status_code == 200
    assert client.put("/api/onboarding/choices", json=change).status_code == 409
