"""What happens to members when a part of Soulplex dies? Real processes, real PostgreSQL, killed without warning.

    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill \\
    PG_STOP='pg_ctl -D /path stop -m immediate' PG_START='pg_ctl -D /path start' python scripts/recovery_drill.py

Without PG_STOP and PG_START it skips the database crash. The database it is given is emptied first. backup_drill.sh
covers restoring a backup. On the hosted service, repeat the worker restart and the restore by hand.
"""

import os
import signal
import subprocess
import sys
import time

import httpx

import production_drill as d


def member(base, inbox, run, name, gender):
    import re

    p = d.Person(base)
    p.email, p.password = f"{name}@recovery.example", "a long password"
    code = re.findall(r"#invite=(\S+)", run("-m", "app.cli", "invite", "--count", "1", "--links").stdout)[0]
    body = {"name": name.title(), "age": 30, "gender": gender, "seeking": ["man" if gender == "woman" else "woman"], "city": "Dubai", "age_min": 24, "age_max": 45, "intent": "relationship"}
    p.call("POST", "/api/auth/register", json={**body, "email": p.email, "password": p.password, "consent": True, "invite": code})
    p.call("POST", "/api/auth/verify-email", json={"token": d.link(inbox.wait(p.email, "Verify"), "verify")})
    p.sign_in(p.email, p.password)
    p.call("POST", "/api/onboarding/age", json={"age": 30, "adult": True})
    p.call("PUT", "/api/privacy/permissions", json={"grants": {"allow_matching": True, "allow_virtual_interactions": True, "allow_shareable_facts": True}})
    for text in ("I cook for friends most Saturdays.", "I'd love to live near the sea one day."):
        p.call("POST", "/api/memories", json={"category": "lifestyle", "content": text, "visibility": "shareable"})
    p.call("PUT", "/api/face", json={"kind": "illustrated", "spec": {"skin": 1, "hair": 2}})
    p.call("PUT", "/api/profile", json={**body, "discovery": True})
    p.call("PUT", "/api/settings", json={"auto_accept": True})
    assert not run("-c", f"from app.db import *; from sqlalchemy import update\nwith SessionLocal() as db: db.execute(update(User).where(User.email=={p.email!r}).values(verified=True)); db.commit()").returncode
    return p


def until(what, test, seconds=60):
    began = time.monotonic()
    while time.monotonic() - began < seconds:
        try:
            if test():
                return time.monotonic() - began
        except (httpx.HTTPError, AssertionError):
            pass
        time.sleep(0.3)
    raise AssertionError(f"{what}: not within {seconds} s")


def find(needle):
    """Our own API or worker, by what it was started with and by who started it."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            parts = open(f"/proc/{pid}/cmdline").read().split("\0")
            parent = int(open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError):
            continue
        if needle in parts and parent == os.getpid():
            found.append(int(pid))
    return found


class Slow(d.Model):
    """About a second a line, as a real model takes, so that something can die in the middle."""

    def do_POST(self):
        time.sleep(1.2)
        super().do_POST()


def main():
    stop, start = os.environ.get("PG_STOP"), os.environ.get("PG_START")
    d.Model.invented = 1
    extra = []
    with d.stage(Slow, crashes=True, AI_DAILY_TOKEN_LIMIT="9000000") as (base, inbox, run, env):
        try:
            a, b = member(base, inbox, run, "rima", "woman"), member(base, inbox, run, "sami", "man")
            here = lambda p, sid: p.call("GET", "/api/scenes/" + sid)
            ask = lambda venue: a.call("POST", "/api/scenes", json={"partner_id": a.call("GET", "/api/candidates")["candidates"][0]["id"], "venue": venue})["id"]

            # 1. the worker is killed in the middle of a date
            sid = ask("walk")
            until("the date gets going", lambda: here(a, sid)["progress"] >= 2)
            os.kill(find("app.worker")[0], signal.SIGKILL)
            extra.append(subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=d.ROOT / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            took = until("the interrupted date is closed", lambda: here(a, sid)["status"] == "failed", 200)
            s = here(a, sid)
            assert "interrupted" in s["error"] and not (s["output"] or {}).get("dialogue"), s["error"]
            assert here(b, sid)["status"] == "failed"
            d.ok(f"worker killed mid-date: both told it was interrupted after {took:.0f} s, no half conversation shown")
            sid = ask("cafe")
            until("the date can be asked for again", lambda: here(a, sid)["status"] == "completed", 90)
            d.ok("asked again: the new worker finished it")
            for p in (a, b):
                p.call("PUT", f"/api/scenes/{sid}/participation", json={"reviewed": True, "decision": "accept", "contribution": ""})
            for p in (a, b):
                p.call("POST", f"/api/scenes/{sid}/chat", json={"start": True})
            said = lambda: [m["text"] for m in b.call("GET", f"/api/scenes/{sid}/messages")]

            # 2. the website is killed while people are signed in and talking
            a.call("POST", f"/api/scenes/{sid}/messages", json={"text": "Sent just before the website died"})
            api = find("app.main:app")[0]
            args = [x for x in open(f"/proc/{api}/cmdline").read().split("\0") if x]
            os.kill(api, signal.SIGKILL)
            os.waitpid(api, 0)
            extra.append(subprocess.Popen(args, cwd=d.ROOT / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            took = until("the website is back", lambda: httpx.get(base + "/api/health", timeout=2).status_code == 200)
            assert said().count("Sent just before the website died") == 1
            a.call("POST", f"/api/scenes/{sid}/messages", json={"text": "And just after"})
            assert said()[-1] == "And just after"
            d.ok(f"website killed: back in {took:.0f} s, everyone still signed in, nothing lost or sent twice")

            # 3. the database crashes during a date
            if stop and start:
                other = ask("garden")
                until("a date is under way", lambda: here(a, other)["progress"] >= 1)
                a.call("POST", f"/api/scenes/{sid}/messages", json={"text": "Sent just before the database crashed"})
                subprocess.run(stop, shell=True, check=True, stdout=subprocess.DEVNULL)
                began = time.monotonic()
                r = a.http.get("/api/scenes", headers={"Cookie": "; ".join(f"{k}={v}" for k, v in a.cookies.items())})
                waited = time.monotonic() - began
                assert r.status_code == 503 and waited < 20 and "psycopg" not in r.text and "sql" not in r.text.lower(), (r.status_code, waited, r.text[:200])
                time.sleep(4)
                subprocess.run(start, shell=True, check=True, stdout=subprocess.DEVNULL)
                took = until("the site recovers without a restart", lambda: a.call("GET", "/api/scenes") is not None)
                assert said().count("Sent just before the database crashed") == 1
                until("the date ends one way or the other", lambda: here(a, other)["status"] in ("completed", "failed"), 240)
                ended = here(a, other)
                assert ended["status"] == "completed" or ended["error"]
                d.ok(f"database crashed mid-date: a plain 'try again' in {waited:.1f} s, recovered by itself {took:.0f} s after it returned, no message lost, date {ended['status']}")
            else:
                print("SKIP  database crash: set PG_STOP and PG_START")

            # 4. nothing is left hanging, and life goes on
            last = ask("bookshop")
            until("a new date works", lambda: here(a, last)["status"] == "completed", 90)
            stuck = [s["status"] for s in a.call("GET", "/api/scenes") if s["status"] in ("queued", "running")]
            assert not stuck, stuck
            until("the worker is healthy", lambda: httpx.get(base + "/api/health/worker", timeout=5).status_code == 200)
            d.ok("afterwards: a new date works, and no date is stuck")
        finally:
            for p in extra:
                p.terminate()
            for p in extra:
                p.wait(20)
    print("RECOVERY DRILL PASSED")


if __name__ == "__main__":
    main()
