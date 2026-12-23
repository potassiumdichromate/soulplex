"""Date readiness: a verified email, a chosen face, the two permissions and, in the pilot, an operator's approval."""

from app.db import SessionLocal, User

NEW = {
    "name": "Nia",
    "city": "Dubai",
    "gender": "woman",
    "age_min": 25,
    "age_max": 40,
    "intent": "relationship",
    "consent": True,
    "email": "nia@example.com",
    "password": "a-long-password-1",
}


def sign_up(client, **over):
    r = client.post("/api/auth/register", json={**NEW, **over})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    with SessionLocal() as db:  # the seeded men only see women aged 25-40 seeking men
        u = db.query(User).filter_by(email=NEW["email"]).one()
        u.age, u.seeking = 29, ["man"]
        u.age_verified = True  # both apps ask this straight after sign-up
        db.commit()
    return r.json()["user"]


def verify_email():
    with SessionLocal() as db:
        u = db.query(User).filter_by(email=NEW["email"]).one()
        u.email_verified = True
        from app.domain import auto_discovery

        auto_discovery(u)
        db.commit()


def pick_face(client):
    r = client.put("/api/face", json={"kind": "illustrated", "spec": {}})
    assert r.status_code == 200, r.text
    return r.json()


def test_new_member_is_blocked_until_email_and_face(client):
    sign_up(client)
    r = client.get("/api/candidates").json()
    assert r["blocked"] and "email" in r["reason"].lower()
    verify_email()
    r = client.get("/api/candidates").json()
    assert r["blocked"] and "appearance" in r["reason"].lower()  # the automatic placeholder doesn't count


def approve():
    """An operator approves the new member for the pilot."""
    with SessionLocal() as db:
        db.query(User).filter_by(email=NEW["email"]).one().verified = True
        db.commit()


def allow_dates(client):
    r = client.put("/api/privacy/permissions", json={"grants": {"allow_matching": True, "allow_virtual_interactions": True}})
    assert r.status_code == 200, r.text


def test_dates_need_an_explicit_opt_in(client):
    """P0-02: a fresh member has every optional use off; the server refuses dates until they opt in."""
    sign_up(client)
    verify_email()
    pick_face(client)
    grants = client.get("/api/privacy/permissions").json()["grants"]
    assert not any(grants.values())
    r = client.get("/api/candidates").json()
    assert r["blocked"] and "allow" in r["reason"].lower()
    started = client.post("/api/agent/explore", json={"count": 1})
    assert started.status_code in (400, 403, 409) or not started.json().get("started")


def test_email_face_opt_in_and_approval_are_enough_no_traits(client):
    sign_up(client)
    verify_email()
    me = pick_face(client)
    assert me["discovery"] is True  # switched on automatically once ready
    assert me["verified"] is False
    allow_dates(client)
    r = client.get("/api/candidates").json()
    assert r["blocked"] and "approves" in r["reason"], r  # the pilot's operator approval comes last
    assert client.post("/api/agent/explore", json={"count": 1}).status_code == 409
    approve()
    r = client.get("/api/candidates").json()
    assert not r["blocked"], r
    assert r["candidates"], "should see seeded members without having taught any traits"
    started = client.post("/api/agent/explore", json={"count": 1})
    assert started.status_code == 200, started.text
    assert started.json()["started"], started.json()


def test_auto_discovery_only_once(client):
    sign_up(client)
    verify_email()
    pick_face(client)
    with SessionLocal() as db:  # they turn discovery off themselves
        u = db.query(User).filter_by(email=NEW["email"]).one()
        u.discovery = False
        db.commit()
    assert pick_face(client)["discovery"] is False  # a new face doesn't switch it back on
