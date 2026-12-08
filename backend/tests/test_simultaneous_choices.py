"""Both people choosing at the same moment. Each request is held for a moment between writing its own choice and
reading the other's, the window where, without a lock, each would miss the other's yes."""

import time

import app.main as main
from test_concurrency import drain, member, together
from ids import seen, uid


def date(maya, arjun):
    sid = maya.post("/api/scenes", json={"partner_id": seen(uid("maya"), uid("arjun")), "venue": "cafe"}).json()["id"]
    drain()
    return sid


def test_both_sharing_at_the_same_moment_reveals_the_profiles(client, monkeypatch):
    maya, arjun = member("maya"), member("arjun")
    sid = date(maya, arjun)
    real = main._both_accepted

    def slow(db, sid):
        time.sleep(0.4)
        return real(db, sid)

    monkeypatch.setattr(main, "_both_accepted", slow)
    yes = lambda c: c.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"})
    results = together(lambda: yes(maya), lambda: yes(arjun))
    assert sorted(r.status_code for r in results) in ([200, 200], [200, 409]), [r.text for r in results]
    assert maya.get(f"/api/scenes/{sid}").json()["revealed"]
    assert arjun.get(f"/api/scenes/{sid}").json()["revealed"]


def test_both_starting_the_chat_at_the_same_moment_opens_it(client, monkeypatch):
    maya, arjun = member("maya"), member("arjun")
    sid = date(maya, arjun)
    for c in (maya, arjun):
        assert c.put(f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept"}).status_code == 200
    real = main.log

    def slow(db, user, kind, resource=""):
        real(db, user, kind, resource)
        if kind == "chat_requested":
            time.sleep(0.4)

    monkeypatch.setattr(main, "log", slow)
    start = lambda c: c.post(f"/api/scenes/{sid}/chat", json={"start": True})
    results = together(lambda: start(maya), lambda: start(arjun))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert maya.get(f"/api/scenes/{sid}").json()["chat"] == "open"
