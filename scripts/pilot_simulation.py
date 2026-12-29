"""A pilot's worth of simulated members, all at once, in production mode. Then it looks for anything that leaked.

    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill python scripts/pilot_simulation.py --members 36 --minutes 3

Each member signs up through the real API, then does what people do in no fixed order: search, send their twin, accept
or decline, share a profile, chat, change their mind, reword what they shared, block, report, sign out, delete their
account. Everything the server ever sends anyone is searched for other people's private words, emails and internal ids,
and for real names shown before both people agreed. The scripted model says nothing about how twins sound.
"""

import argparse
import json
import os
import random
import statistics
import threading
import time
from collections import Counter, defaultdict

import httpx

from production_drill import Model, Person, link, ok, stage

NAMES = "Aaliya Bilal Chitra Dawud Eman Farid Ghada Hamza Ishaan Jumana Kavya Layth Mahira Nasser Ojas Pallavi Qasim Rania Sameer Tahira Umair Varun Wafa Xerxes Yasmin Zubin Anoushka Basim Cyra Devraj Elham Faisal Gauri Harith Inaya Jatin Kamila Laith Meher Nabil".split()
LIKES = ["I love a slow Saturday with coffee and a book.", "I'm happiest near the sea.", "I cook for friends most Saturdays.", "I like to talk things through the same evening.",
         "I take a moment before I answer in a disagreement.", "I'd love to live near the sea one day.", "I walk every evening after dinner.", "I value honesty above charm.",
         "I want to travel more in the next few years.", "I read old detective novels.", "I need quiet mornings.", "I dance badly and often."]
SAY = ["Hello! Your twin made a good case for you.", "What did your weekend look like?", "Ha, mine would never say that.", "Tell me about the sea thing.", "Coffee in person sometime?"]


class Member(Person):
    def __init__(self, base, number, watch):
        super().__init__(base)
        self.n, self.watch, self.name = number, watch, NAMES[number % len(NAMES)] + ("" if number < len(NAMES) else "x")
        self.email, self.password = f"member{number}@people.example", f"a long password {number}"
        self.secret = f"zqsecret{number}zq"  # in a private note: nobody else may ever receive it
        self.gone = False
        self.stays = False  # needed at the end, to look at the chat the other one left
        self.rng = random.Random(number)

    def call(self, method, path, expect=200, **kwargs):
        began = time.monotonic()
        r = self.http.request(method, path, headers={"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}, **kwargs)
        self.watch.saw(self, method, path, r, time.monotonic() - began)
        for line in r.headers.get_list("set-cookie"):
            name, value = line.split(";", 1)[0].split("=", 1)
            self.cookies[name] = value
        self.http.cookies.clear()
        self.status = r.status_code
        return r.json() if "json" in r.headers.get("content-type", "") else r.text


class Watch:
    def __init__(self):
        self.lock, self.errors, self.took, self.did = threading.Lock(), [], defaultdict(list), Counter()
        self.received = defaultdict(list)
        self.busy = []  # answered "busy, please try again"
        self.said = {}  # message text: the date it was sent on
        self.couple = {}  # date: its two people, read from the database while it still exists
        self.by_id = {}
        self.left = None  # (date, who stayed): the chat somebody deleted their account in the middle of

    def note_couples(self, stop):
        """A deleted account takes its dates with it, so who was on each one is written down while they last."""
        import psycopg

        with psycopg.connect(os.environ["TEST_DATABASE_URL"].replace("+psycopg", ""), autocommit=True) as db:
            while True:
                last = stop.wait(1)
                for sid, a, b in db.execute("select id, a, b from scenes"):
                    self.couple[sid] = (a, b)
                if last:
                    return

    def saw(self, who, method, path, r, seconds):
        with self.lock:
            self.took[method + " " + "/".join(p if len(p) < 20 else ":id" for p in path.split("?")[0].split("/"))].append(seconds)
            if r.status_code >= 500 and r.status_code != 503:
                self.errors.append((who.name, method, path, r.status_code, r.text[:200]))
            if r.status_code == 503:
                self.busy.append(path)
            if r.status_code < 400:
                self.received[who.n].append((path, r.text))


def join(m, invite, inbox, operator, city="Dubai"):
    gender = "woman" if m.n % 2 else "man"
    body = {"name": m.name, "age": 26 + m.n % 14, "gender": gender, "seeking": ["man" if m.n % 2 else "woman"], "city": city, "age_min": 24, "age_max": 45,
            "intent": "relationship" if m.n % 4 < 2 else "marriage", "contact": f"private-contact-{m.n}"}
    m.call("POST", "/api/auth/register", json={**body, "email": m.email, "password": m.password, "consent": True, "invite": invite})
    m.call("POST", "/api/auth/verify-email", json={"token": link(inbox.wait(m.email, "Verify", 90), "verify")})
    m.sign_in(m.email, m.password)
    m.call("POST", "/api/onboarding/age", json={"age": body["age"], "adult": True})
    m.call("PUT", "/api/privacy/permissions", json={"grants": {"allow_matching": True, "allow_virtual_interactions": True, "allow_shareable_facts": True}})
    for text in m.rng.sample(LIKES, m.rng.randint(1, 4)):
        m.call("POST", "/api/memories", json={"category": "lifestyle", "content": text, "visibility": "shareable"})
    m.call("POST", "/api/memories", json={"category": "values", "content": f"Only mine: {m.secret}", "visibility": "private"})
    m.call("POST", "/api/memories", json={"category": "values", "content": f"Guide me: {m.secret}", "visibility": "twin"})
    m.call("PUT", "/api/face", json={"kind": "illustrated", "spec": {"skin": m.n % 4, "hair": m.n % 5}})
    m.call("PUT", "/api/profile", json={**body, "discovery": True})
    m.call("PUT", "/api/settings", json={"auto_accept": m.rng.random() < 0.5, "email_updates": m.rng.random() < 0.5})
    with operator.turn:
        operator.call("PATCH", f"/api/admin/users/{m.id}", json={"verified": True, "disabled": False})
    left = m.call("POST", "/api/twin/authorize")["missing"]
    assert not left, (m.name, left)


def live(m, until):
    """Do things until time is up."""
    count = m.watch.did
    while time.monotonic() < until and not m.gone:
        try:
            step(m, count)
        except httpx.HTTPError as exc:
            m.watch.errors.append((m.name, "connection", type(exc).__name__))
        time.sleep(m.rng.uniform(0.05, 0.5))


def leave_mid_chat(m, sid, count):
    """Every run: the first member whose message arrives while both are here deletes their account there and then. Chats
    open and close all the time, so waiting for the end of the run to find one open would often find none."""
    watch = m.watch
    with watch.lock:
        stays = next((watch.by_id[u] for u in watch.couple.get(sid, ()) if u != m.id and u in watch.by_id), None)
        if watch.left or not stays or stays.gone:
            return False
        watch.left, stays.stays = (sid, stays), True
    m.call("DELETE", "/api/account", json={"confirmation": "DELETE", "password": m.password})
    assert m.status == 200, m.status
    m.gone = True
    count["deleted their account"] += 1
    return True


def step(m, count):
    roll = m.rng.random
    dates = m.call("GET", "/api/scenes")
    for path in m.rng.sample(["/api/me", "/api/memories", "/api/dates", "/api/island", "/api/insights", "/api/candidates", "/api/onboarding", "/api/export"], 2):
        m.call("GET", path)
    if not isinstance(dates, list):
        return
    if roll() < 0.35:
        m.call("POST", "/api/agent/explore", json={"count": 1})
        count["twin sent"] += m.status == 200
    for s in m.rng.sample(dates, min(3, len(dates))):
        url = "/api/scenes/" + s["id"]
        if s["status"] == "invited" and s.get("incoming"):
            yes = roll() < 0.85
            m.call("POST", url + "/respond", json={"accept": yes})
            count["invitation " + ("accepted" if yes else "declined")] += m.status == 200
        elif s["status"] == "completed":
            m.call("GET", url)
            if s["chat"] == "open":
                if roll() < 0.7:
                    text = f"{m.rng.choice(SAY)} [{m.n}-{m.rng.randrange(10**9)}]"
                    with m.watch.lock:
                        m.watch.said[text] = s["id"]
                    m.call("POST", url + "/messages", json={"text": text})
                    count["message sent"] += m.status == 200
                    if m.status == 200 and leave_mid_chat(m, s["id"], count):
                        return
                m.call("GET", url + "/messages")
                if roll() < 0.05:
                    m.call("POST", url + "/withdraw")
                    count["withdrew"] += m.status == 200
            elif s["revealed"]:
                m.call("POST", url + "/chat", json={"start": roll() < 0.9})
            elif s["mine"]["decision"] == "pending" and not s["stale"]:
                yes = roll() < 0.75
                m.call("PUT", url + "/participation", json={"reviewed": True, "decision": "accept" if yes else "pass", "contribution": ""})
                count["said yes" if yes else "passed"] += m.status == 200
    odd = roll()
    if odd < 0.04:
        facts = [f for f in m.call("GET", "/api/memories") if f["visibility"] == "shareable"]
        if facts:
            f = m.rng.choice(facts)
            m.call("PATCH", "/api/memories/" + f["id"], json={"content": m.rng.choice(LIKES), "visibility": m.rng.choice(["private", "shareable"]), "status": "approved", "expected_version": f["version"]})
            count["changed a shared note"] += m.status == 200
    elif odd < 0.05 and dates:
        m.call("POST", "/api/blocks/" + m.rng.choice(dates)["partner"]["id"])
        count["blocked someone"] += m.status == 200
    elif odd < 0.06 and dates:
        m.call("POST", "/api/reports", json={"target_id": m.rng.choice(dates)["partner"]["id"], "reason": "Made me uncomfortable in chat."})
        count["reported someone"] += m.status == 200
    elif odd < 0.07:
        m.call("POST", "/api/privacy/revoke", json={"purpose": "allow_matching"})
        m.call("PUT", "/api/privacy/permissions", json={"grants": {"allow_matching": True}})
        count["paused matching"] += 1
    elif odd < 0.08:
        m.call("POST", "/api/auth/logout")
        for _ in range(4):  # a person who is told "busy, try again" does
            out = m.call("POST", "/api/auth/login", json={"email": m.email, "password": m.password})
            if m.status == 200:
                break
            time.sleep(2)
        assert m.status == 200, (m.status, out)
        m.http.headers["X-CSRF-Token"] = out["csrf"]
        count["signed out and in"] += 1
    elif odd < 0.083 and m.n % 5 == 0 and not m.stays:
        m.call("DELETE", "/api/account", json={"confirmation": "DELETE", "password": m.password})
        if m.status == 200:
            m.gone = True
            count["deleted their account"] += 1


def early_names(received, names):
    """Dates sent to someone with the partner's real name on them while that same answer says nothing was revealed."""

    def walk(x):
        if isinstance(x, dict):
            partner = x.get("partner")
            if isinstance(partner, dict) and "revealed" in x:
                yield x["id"], partner.get("name") in names, bool(x["revealed"])
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)

    seen = [(path, *d) for path, text in received if text[:1] in "[{" for d in walk(json.loads(text))]
    early_names.checked += len(seen)
    early_names.named += sum(real for _, _, real, _ in seen)
    return sorted({(path, sid) for path, sid, real, revealed in seen if real and not revealed})


early_names.checked = early_names.named = 0


def judge(members, watch, rows):
    """Search everything each member received. rows: every date as the database has it."""
    problems = list(watch.errors)
    knew = defaultdict(set)  # viewer: whose real name they were allowed to see, at any time
    for s in rows["dates"]:
        if s["revealed_ever"]:
            knew[s["a"]].add(s["b"])
            knew[s["b"]].add(s["a"])
    for m in members:
        text = "\n".join(t for _, t in watch.received[m.n])
        for other in members:
            if other is m or other.gone:  # their dates are gone too, so what was allowed can no longer be told
                continue
            for what, needle in (("private note", other.secret), ("email", other.email), ("contact", f'private-contact-{other.n}"'), ("internal id", other.id)):
                if needle in text:
                    problems.append((m.name, "received the", what, "of", other.name, next(p for p, t in watch.received[m.n] if needle in t)))
            # a deleted member's dates are gone from the database, so early_names below covers them instead
            if not m.gone and other.id not in knew[m.id] and f'"{other.name}"' in text:
                problems.append((m.name, "saw the real name of", other.name, next(p for p, t in watch.received[m.n] if f'"{other.name}"' in t)))
        problems += [(m.name, "was sent a real name on a date nobody had revealed", *x) for x in early_names(watch.received[m.n], {o.name for o in members if o is not m})]
        for said, sid in watch.said.items():
            if m.id not in watch.couple.get(sid, ()) and said in text:
                problems.append((m.name, "read a message from a chat that isn't theirs"))
    for s in rows["dates"]:
        if s["chat"] == "open" and not s["revealed_ever"]:
            problems.append(("chat open without a reveal", s["id"]))
        if s["revealed_ever"] and s["yes_events"] < 2:
            problems.append(("revealed without two yeses", s["id"]))
        if s["status"] == "completed" and s["lines"] != 8:
            problems.append(("a finished date without eight lines", s["id"]))
    stuck = [s["id"] for s in rows["dates"] if s["status"] in ("queued", "running")]
    if stuck:
        problems.append(("dates still waiting after the others finished", len(stuck)))
    pairs = Counter((min(s["a"], s["b"]), max(s["a"], s["b"])) for s in rows["dates"] if s["status"] in ("invited", "queued", "running"))
    problems += [("the same couple has two dates waiting", p) for p, n in pairs.items() if n > 1]
    problems += [("left after deletion", *x) for x in rows["left"]]
    return problems


LOOK = """
import json, sys
from sqlalchemy import select
from app.db import SessionLocal, Scene, Event, Memory, User, DirectMessage, Setting
gone = json.loads(sys.argv[1])
with SessionLocal() as db:
    yes = {}
    for e in db.scalars(select(Event).where(Event.kind == 'human_accept')):
        yes.setdefault(e.resource, set()).add(e.user_id)
    shown = {e.resource for e in db.scalars(select(Event).where(Event.kind == 'profiles_revealed'))}
    dates = [dict(id=s.id, a=s.a, b=s.b, status=s.status, chat=s.chat, error=s.error, revealed_ever=bool(s.revealed) or s.id in shown, yes_events=len(yes.get(s.id, ())),
                  lines=len((s.output or {}).get('dialogue') or [])) for s in db.scalars(select(Scene))]
    left = [(t.__tablename__, u) for u in gone for t, c in ((User, User.id), (Memory, Memory.user_id), (DirectMessage, DirectMessage.sender_id), (Scene, Scene.a), (Scene, Scene.b), (Event, Event.user_id))
            if db.scalar(select(c).where(c == u).limit(1))]
    left += [('settings', s.key) for s in db.scalars(select(Setting)) for u in gone if u in s.key]
print('ROWS' + json.dumps(dict(dates=dates, left=left)))
"""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--members", type=int, default=36)
    p.add_argument("--minutes", type=float, default=3)
    args = p.parse_args()
    if not 4 <= args.members <= len(NAMES):
        raise SystemExit(f"Use --members 4 to {len(NAMES)}.")
    Model.invented = 1  # the drill tests invention; here the stand-in behaves
    watch = Watch()
    with stage(AI_DAILY_TOKEN_LIMIT="50000000", TRUSTED_IP_HEADER="x-real-ip") as (base, inbox, run, _):
        from production_drill import code
        import re

        invites = re.findall(r"#invite=(\S+)", run("-m", "app.cli", "invite", "--count", str(args.members + 1), "--links").stdout)
        operator = Person(base)
        operator.turn = threading.Lock()
        operator.http.headers["x-real-ip"] = "10.9.9.9"
        operator.call("POST", "/api/auth/register", json={"name": "Operator", "age": 40, "gender": "woman", "seeking": ["man"], "city": "Dubai", "age_min": 25, "age_max": 45, "intent": "dating",
                                                          "email": "op@people.example", "password": "operator password", "consent": True, "invite": invites.pop()})
        operator.call("POST", "/api/auth/verify-email", json={"token": link(inbox.wait("op@people.example", "Verify"), "verify")})
        run("-m", "app.cli", "promote", "--email", "op@people.example")
        secret = re.search(r"secret=([A-Z2-7]+)", run("-m", "app.mfa", "setup", "op@people.example").stdout)[1]
        operator.sign_in("op@people.example", "operator password")
        operator.call("POST", "/api/admin/mfa/verify", json={"code": code(secret)})

        members = [Member(base, n, watch) for n in range(args.members)]
        for m in members:
            m.http.headers["x-real-ip"] = f"10.0.{m.n}.1"
        failed = []

        def guarded(f, *a):
            try:
                f(*a)
            except BaseException as exc:
                failed.append((a[0].name, f.__name__, repr(exc)[:300]))

        def everyone(f, *rest):
            threads = [threading.Thread(target=guarded, args=(f, m, *(r[m.n] if isinstance(r, list) else r for r in rest))) for m in members]
            [t.start() for t in threads]
            [t.join() for t in threads]

        everyone(join, invites, inbox, operator)
        assert not failed, failed[:3]
        ok(f"{len(members)} members signed up at the same time and were approved")
        watch.by_id = {m.id: m for m in members}
        until = time.monotonic() + args.minutes * 60
        stop = threading.Event()
        notes = threading.Thread(target=watch.note_couples, args=(stop,))
        notes.start()
        everyone(live, until)
        for _ in range(12):  # nobody has written to anyone yet: carry on for up to three minutes more
            if watch.left or failed:
                break
            everyone(live, time.monotonic() + 15)
        stop.set()
        notes.join()
        assert not failed, failed[:3]
        if not watch.left:
            raise SystemExit("Nobody had an open chat to test deletion with. Run it for longer.")
        sid, stays = watch.left
        stays.call("GET", f"/api/scenes/{sid}/messages")
        assert stays.status == 404, f"a deleted member's chat still answers {stays.status}"
        ok("a member deleted their account in the middle of a chat, and the chat went with them")
        assert watch.couple, "nobody wrote down who was on which date, so chats could not be checked"
        for _ in range(180):  # let waiting dates finish
            here = next(m for m in members if not m.gone)
            rows = json.loads(run("-c", LOOK, json.dumps([m.id for m in members if m.gone])).stdout.split("ROWS")[1])
            if not any(s["status"] in ("queued", "running") for s in rows["dates"]):
                break
            time.sleep(1)
        for m in members:  # one last look at everything, after all the changes
            if not m.gone:
                for path in ("/api/scenes", "/api/dates", "/api/search", "/api/insights", "/api/candidates", "/api/export", "/api/public/island"):
                    m.call("GET", path)
        ok(f"{args.minutes:g} minutes of use: " + ", ".join(f"{n} {what}" for what, n in watch.did.most_common()))
        problems = judge(members, watch, rows)
    dates = Counter(s["status"] for s in rows["dates"])
    print("Dates:", dict(dates), "| profiles shared:", sum(s["revealed_ever"] for s in rows["dates"]), "| chats opened:", sum(bool(s["chat"]) for s in rows["dates"]))
    print(f"{len(watch.said)} messages checked against who was in each chat, {sum(sid not in {s['id'] for s in rows['dates']} for sid in watch.said.values())} of them from chats a deleted account took with it")
    for why, n in Counter(s["error"] for s in rows["dates"] if s["status"] == "failed").most_common():
        print(f"  not held, {n}: {why}")
    everything = sorted(t for v in watch.took.values() for t in v)
    print(f"{len(everything)} requests. Typical {statistics.median(everything) * 1000:.0f} ms, slowest 1 in 20 {everything[int(len(everything) * 0.95)] * 1000:.0f} ms, slowest {everything[-1] * 1000:.0f} ms")
    for name, v in sorted(watch.took.items(), key=lambda kv: -statistics.median(kv[1]))[:5]:
        print(f"  {name}: {statistics.median(v) * 1000:.0f} ms typical, {max(v) * 1000:.0f} ms at worst ({len(v)})")
    print(f"Told to try again because it was busy: {len(watch.busy)}")
    if len(watch.busy) > len(everything) / 200:
        problems.append((f"busy too often: {len(watch.busy)} of {len(everything)}", Counter(watch.busy).most_common(3)))
    print(f"{early_names.checked} dates sent to members were read; {early_names.named} carried a real name, each checked against its reveal")
    if problems:
        print(f"\n{len(problems)} PROBLEMS")
        for x in problems[:40]:
            print("  ", x)
        raise SystemExit(1)
    print("SIMULATION PASSED: no server errors, nothing leaked, every reveal had two yeses, nothing left of deleted accounts")


if __name__ == "__main__":
    main()
