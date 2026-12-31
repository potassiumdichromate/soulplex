"""Is the deployed site the build you tested, set up the way the pilot needs? Run it from any computer after each deploy.

    python scripts/hosted_check.py https://staging.soulplex.xyz

It only reads: it signs nobody up, sends no email and changes nothing. It needs Python 3.10+ and `pip install httpx`.
It can't see alerts, email, the AI model or a phone: the lines at the end say how to check those.
"""

import re
import socket
import ssl
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

failed = []


def check(ok, what, why=""):
    print(("PASS  " if ok else "FAIL  ") + what + ("" if ok or not why else f": {why}"), flush=True)
    if not ok:
        failed.append(what)
    return ok


def main(site, local=False):
    url = urlsplit(site)
    host = url.hostname
    expected = re.search(r'"([\d.]+)"', (Path(__file__).resolve().parents[1] / "backend/app/version.py").read_text())[1]
    with httpx.Client(base_url=site.rstrip("/"), timeout=20, headers={"User-Agent": "soulplex-hosted-check"}) as web:
        try:
            r = web.get("/api/health")
        except httpx.HTTPError as exc:
            check(False, "the site answers", type(exc).__name__)
            return 1
        if not check(r.status_code == 200 and "json" in r.headers.get("content-type", ""), "the site answers", str(r.status_code)):
            return 1
        h = r.json()
        check(h.get("version") == expected, f"it runs {expected}, the version of this folder", f"it runs {h.get('version')}")
        check(h.get("invite_only") is True, "sign-up needs an invitation")
        check(h.get("worker") == "ok" and web.get("/api/health/worker").status_code == 200, "the worker is running", str(h.get("worker")))
        r = web.post("/api/early-access", json={"email": "not an address", "adult": True})
        check(r.status_code == 422, "visitors without a code can ask for one", str(r.status_code))

        check(h.get("notice") is True, "the privacy notice and terms name who runs the site", "SITE_OWNER or CONTACT_EMAIL is not set")
        check(all(web.get(p).status_code == 200 for p in ("/privacy", "/terms")), "the privacy notice and terms open")
        check(web.get("/share.jpg").headers.get("content-type") == "image/jpeg", "a link shows a picture when it is shared")

        if not local:
            check(url.scheme == "https", "the address is https")
            r = httpx.get(f"http://{host}/", timeout=20)
            check(r.status_code in (301, 302, 307, 308) and r.headers.get("location", "").startswith("https://"), "http goes to https", str(r.status_code))
            with socket.create_connection((host, url.port or 443), 15) as raw, ssl.create_default_context().wrap_socket(raw, server_hostname=host) as s:
                days = (ssl.cert_time_to_seconds(s.getpeercert()["notAfter"]) - time.time()) / 86400
            check(days > 14, "the certificate is good for more than two weeks", f"{days:.0f} days left")

        page = web.get("/")
        head = page.headers
        check(page.status_code == 200 and "Soulplex" in page.text, "the front page loads")
        check("max-age" in head.get("strict-transport-security", ""), "browsers are told to keep to https")
        check("default-src" in head.get("content-security-policy", "") or "script-src" in head.get("content-security-policy", ""), "a content security policy is set")
        check(head.get("x-content-type-options") == "nosniff", "file types can't be guessed")
        check(web.get("/api/me").headers.get("cache-control") == "no-store", "private answers are never cached")
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.text)
        got = [web.get(a) for a in assets]
        check(assets and all(a.status_code == 200 for a in got), "scripts and styles load", ", ".join(str(a.status_code) for a in got) or "none found")
        check(all("immutable" in a.headers.get("cache-control", "") for a in got), "returning visitors don't download them again")
        script = max(got, key=lambda a: len(a.content), default=None)
        check(script is not None and script.headers.get("content-encoding") in ("gzip", "br", "zstd"), "they are compressed")

        closed = ["/api/me", "/api/candidates", "/api/scenes", "/api/memories", "/api/export", "/api/blocks", "/api/admin", "/api/admin/analytics", "/api/island"]
        open_ = [p for p in closed if web.get(p).status_code != 401]
        check(not open_, "nothing private answers without signing in", ", ".join(open_))
        check(web.post("/api/auth/demo/maya").status_code in (404, 405), "demo sign-in is gone")
        check(web.get("/api/openapi.json").status_code != 200 and web.get("/api/docs").status_code != 200, "the list of internal addresses isn't public")
        r = web.post("/api/auth/register", json={"name": "Check", "age": 30, "gender": "woman", "seeking": ["man"], "city": "Dubai", "age_min": 25, "age_max": 40, "intent": "relationship",
                     "email": "hosted-check@example.com", "password": "not a real sign-up", "consent": True, "invite": "not-a-code"}, headers={"Origin": "https://somewhere-else.example"})
        check(r.status_code == 403, "other websites can't send requests to it", str(r.status_code))
        island = web.get("/api/public/island")
        check(island.status_code == 200 and any(x.get("ambient") for x in island.json().get("live", [])), "'Watch an example date' has examples")
        check(web.get("/app/").status_code in (301, 302, 307, 308, 404), "the phone app address is off: one website for everyone")

        times = []
        for _ in range(20):
            t = time.monotonic()
            web.get("/api/health")
            times.append(time.monotonic() - t)
        check(statistics.median(times) < 1, f"answers quickly: {statistics.median(times) * 1000:.0f} ms typical, {max(times) * 1000:.0f} ms slowest of 20 from here")

    print("\nHOSTED CHECK PASSED" if not failed else f"\n{len(failed)} to fix: " + "; ".join(failed))
    print("""
Still by hand:
  Alerts   Operator page, Safety: all five ready, then "Send a test alert". Both people see it.
  Email    Sign up a test account in Gmail, iCloud and Outlook. Not in spam.
  Recovery On staging, restart the worker during a date, and restore last night's backup into a new database (DEPLOYMENT.md, section 8).
  Phones   LIVE_TEST_SCRIPT.md, on an iPhone and an Android, and from a link inside WhatsApp and Instagram.""")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2 or not sys.argv[1].startswith("http"):
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1], local="--local" in sys.argv))
