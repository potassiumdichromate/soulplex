"""1.3.0: livelier dates, one voice per person, a pass mark from two readers, and reports that reach a person."""

import asyncio
import csv
import time

import pytest

import app.alerts as alerts
import app.director as director
import app.rehearse as rehearse
from app.db import Report, SessionLocal, User
from app.erasure import erase
from ids import seen, uid


def said(*texts, who="a"):
    return [{"speaker_id": who, "speaker": who, "text": t, "fact_ids": []} for t in texts]


def test_the_light_turn_changes_from_date_to_date_but_not_when_asked_again():
    actor = {"id": "a", "facts": []}
    dates = [said(f"Hello from table {n}.", f"A reply, number {n}.", "And more.") for n in range(40)]
    first = [director.direction(4, actor, d) for d in dates]
    assert first == [director.direction(4, actor, d) for d in dates]
    assert {next(i for i, l in enumerate(director.LIGHT) if t.startswith(l)) for t in first} == {0, 1, 2}
    assert not any("LIGHT" in director.direction(t, actor, dates[0]) for t in range(1, 9))


def test_one_voice_for_everybody_is_counted():
    same = "I think it is lovely to meet you here today."
    three = [said(same, who="Pearl"), said(same, who="Olive"), said("The harbour smells of diesel and oranges tonight.", who="Jade")]
    assert [(d, i, who) for d, i, who in director.alike(three)] == [(0, 0, "Olive"), (1, 0, "Pearl")]
    # somebody repeating their own turn of phrase on another date is a manner, not a fault
    assert director.alike([said(same, who="Pearl"), said(same, who="Pearl")]) == []


def sheet(path, marks, invented="no"):
    head = ["Date", "Turn", "Speaker", "Line", "What this person approved", "Speaking style", "Invented? (yes/no)", "Sounds human? (1-5)", "Sounds like them? (1-5)", "Note"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(head)
        for i, (human, like) in enumerate(marks):
            w.writerow([1, i + 1, "Pearl Cove", "A line.", "nothing", "Dry", invented if i == 0 else "no", human, like, ""])


def test_two_readers_decide_and_one_invented_line_stops_it(tmp_path, capsys):
    good = [(5, 4)] * 9 + [(3, 3)]
    sheet(tmp_path / "lines-a.csv", good)
    assert rehearse.score(tmp_path) == 1 and "2 people must" in capsys.readouterr().out
    sheet(tmp_path / "lines-b.csv", good)
    assert rehearse.score(tmp_path) == 0 and "READY" in capsys.readouterr().out
    sheet(tmp_path / "lines-b.csv", good, invented="Yes")
    assert rehearse.score(tmp_path) == 1 and "INVENTED, date 1 turn 1" in capsys.readouterr().out
    sheet(tmp_path / "lines-b.csv", [(5, 2)] * 10)
    assert rehearse.score(tmp_path) == 1 and "0% sound like the person" in capsys.readouterr().out
    sheet(tmp_path / "lines-b.csv", good[:5] + [("", "")] * 5)
    assert rehearse.score(tmp_path) == 1 and "only 5 of 10" in capsys.readouterr().out


@pytest.fixture()
def heard(monkeypatch):
    alerts._sent.clear()
    out = []
    monkeypatch.setenv("ALERT_WEBHOOK_URL", "https://hooks.example.test/x")
    monkeypatch.setattr(alerts, "_in_background", lambda url, text: out.append(text))
    with SessionLocal() as db:
        db.query(Report).delete()
        db.commit()
    yield out
    alerts._sent.clear()


def test_a_report_reaches_the_team_at_once_and_says_nothing_about_anyone(client, login, heard):
    login("maya")
    words = "He kept asking where I live."
    assert client.post("/api/reports", json={"target_id": seen(uid("maya"), uid("arjun")), "reason": words}).status_code == 200
    assert len(heard) == 1 and "member_report" in heard[0] and "1 open" in heard[0]
    assert not any(x in heard[0].lower() for x in ("maya", "arjun", "live."))


def test_a_report_nobody_answered_is_raised_again(client, heard, monkeypatch):
    alerts.beat()
    with SessionLocal() as db:
        db.add(Report(owner=uid("maya"), target=uid("arjun"), reason="z", created=time.time() - 13 * 3600))
        db.commit()

    async def look():
        task = asyncio.create_task(alerts.watch_worker(every=0.01))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(look())
    assert len(heard) == 1 and "member_report_waiting" in heard[0] and "13 h" in heard[0]
    alerts._sent.clear()
    heard.clear()
    monkeypatch.setenv("REPORT_REPLY_HOURS", "24")
    asyncio.run(look())
    assert heard == []


def test_the_longest_waiting_report_is_first_in_the_console(client, login, heard):
    with SessionLocal() as db:
        for reason, status, age in (("new", "open", 1), ("done", "resolved", 9), ("old", "open", 5)):
            db.add(Report(owner=uid("maya"), target=uid("arjun"), reason=reason, status=status, created=time.time() - age * 3600))
        db.commit()
    login("operator")
    assert [r["reason"] for r in client.get("/api/admin").json()["reports"]] == ["old", "new", "done"]


@pytest.mark.parametrize("url,shown", [("https://forms.example/ask", True), ("mailto:hello@soulplex.xyz", True), ("javascript:alert(1)", False), ("http://plain.example", False), ("", False)])
def test_the_invitation_link_is_only_ever_a_safe_address(client, monkeypatch, url, shown):
    monkeypatch.setenv("INVITE_REQUEST_URL", url)
    assert client.get("/api/health").json()["invite_request"] == (url if shown else "")


def test_a_revealed_partner_comes_with_the_twin_they_met_first():

    from app.domain import anonymous_profile, public_profile, twin_face

    with SessionLocal() as db:
        her, viewer = db.get(User, uid("maya")), uid("arjun")
        assert public_profile(her, True, viewer)["twin"] == twin_face(her) == anonymous_profile(her, viewer)["face"]
        assert "twin" not in public_profile(her)


def test_the_team_can_erase_a_member_but_never_by_accident(client):
    import os
    import subprocess
    import sys

    from app.db import engine

    who = "erase-me@example.com"
    with SessionLocal() as db:
        db.add(User(email=who, password="x", name="Zed", age=30, gender="man", seeking=["woman"], city="Dubai", intent="relationship"))
        db.commit()

    def run(*extra):
        env = {**os.environ, "DATABASE_URL": engine.url.render_as_string(hide_password=False)}
        return subprocess.run([sys.executable, "-m", "app.cli", "erase", "--email", *extra], capture_output=True, text=True, env=env, timeout=60)

    def there():
        with SessionLocal() as db:
            return db.query(User).filter(User.email == who).count()

    assert run(who).returncode and there() == 1  # says what it would do, and stops
    assert run("operator@demo.soulplex.local", "--yes").returncode
    done = run(who.upper(), "--yes")
    assert done.returncode == 0, done.stderr
    assert there() == 0


def test_the_operator_can_tell_who_a_report_is_about_and_act(client, login, heard):
    login("maya")
    assert client.post("/api/reports", json={"target_id": seen(uid("maya"), uid("arjun")), "reason": "He asked where I live."}).status_code == 200
    login("operator")
    data = client.get("/api/admin").json()
    r = data["reports"][0]
    assert r["about"]["email"] == "arjun@demo.soulplex.local" and r["by"]["email"] == "maya@demo.soulplex.local"
    assert client.patch("/api/admin/users/" + r["target"], json={"verified": True, "disabled": True}).status_code == 200
    assert client.get("/api/admin").json()["reports"][0]["about"]["disabled"]
    # two members can share a name and a city; approving one of them needs more than that
    maya = next(m for m in data["members"] if m["id"] == uid("maya"))
    assert maya["email_hint"] == "m•••a@demo.soulplex.local" and "age" in maya and maya["joined"]


def test_a_report_about_someone_who_left_still_reads(client, login, heard):
    with SessionLocal() as db:
        db.add(Report(owner=uid("maya"), target=uid("arjun"), reason="Kept for safety."))
        db.commit()
        for person in ("maya", "arjun"):
            erase(db, db.get(User, uid(person)))
            db.commit()
    login("operator")
    r = client.get("/api/admin").json()["reports"][0]
    assert r["about"] is None and r["by"] is None


def test_too_many_dates_in_a_day_is_said_plainly(client, login):
    from fastapi import HTTPException

    from app.security import quota

    with SessionLocal() as db:
        quota(db, "scene:quota-test", 1, "why")
        with pytest.raises(HTTPException) as e:
            quota(db, "scene:quota-test", 1, "why")
        assert e.value.status_code == 429 and e.value.detail == "why"
        db.rollback()
