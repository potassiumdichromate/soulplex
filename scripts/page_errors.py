"""Pages are broken on purpose in a real browser: does the team learn where, and does anything about the member get out?

    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill python scripts/page_errors.py [--shots folder]

A stand-in for Sentry collects what the server sends, and the browser's own requests are read too. Names, messages and
links are planted wherever an error could pick them up. The database it is given is emptied first.
"""

import argparse
import http.server
import json
import os
import re
import threading
import time
from pathlib import Path

import httpx
import production_drill as drill
from playwright.sync_api import sync_playwright

args = argparse.ArgumentParser()
args.add_argument("--shots", default="")
args = args.parse_args()
NAME, EMAIL, WORDS, TOKEN = "Zubaida", "zubaida@people.example", "karak at midnight", "tok5f2e9c1b7a"
taken = []


class Sentry(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        taken.append((self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"])).decode()))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def wait_for(n):
    for _ in range(60):
        if len(taken) >= n:
            return json.loads(taken[n - 1][2].split("\n")[2])
        time.sleep(0.25)
    raise AssertionError(f"report {n} never arrived")


def where(event):
    frames = event["exception"]["values"][0]["stacktrace"]["frames"]
    return f"{frames[-1]['filename']}:{frames[-1]['lineno']}" if frames else ""


def main():
    sentry = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sentry)
    threading.Thread(target=sentry.serve_forever, daemon=True).start()
    with drill.stage(APP_ENV="development", APP_ORIGIN="http://127.0.0.1:{port}", SENTRY_DSN=f"http://drillkey@127.0.0.1:{sentry.server_port}/7") as (base, inbox, run, env):
        invite = re.search(r"[#?&]invite=([\w-]+)", run("-m", "app.cli", "invite", "--links").stdout)[1]
        member = httpx.Client(base_url=base, timeout=60, headers={"Origin": base})
        joined = member.post("/api/auth/register", json={
            "name": NAME, "age": 31, "city": "Dubai", "gender": "woman", "seeking": ["man"], "age_min": 25, "age_max": 45, "intent": "relationship",
            "consent": True, "email": EMAIL, "password": "a long password", "invite": invite})
        assert joined.status_code == 200, joined.text[:300]
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ.get("CHROME"), args=["--no-sandbox", "--disable-webgl"])
            sent = []

            def tab(signed_in=True):
                context = browser.new_context(viewport={"width": 360, "height": 740}, is_mobile=True, has_touch=True, user_agent=(
                    f"Mozilla/5.0 (Linux; Android 15; {NAME}'s phone) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Mobile Safari/537.36 Instagram 361.0"))
                if signed_in:
                    context.add_cookies([{"name": k, "value": v, "url": base} for k, v in dict(member.cookies).items()])
                page = context.new_page()
                page.set_default_timeout(15000)
                page.on("request", lambda r: sent.append((r.post_data or "", r.all_headers())) if r.url.endswith("/api/page-error") else None)
                return page

            def shot(page, name):
                assert page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 1, name
                if args.shots:
                    Path(args.shots).mkdir(parents=True, exist_ok=True)
                    page.wait_for_timeout(300)
                    page.screenshot(path=f"{args.shots}/{name}.png")

            # 1. An answer a page can't draw. The words in it end up in the browser's error.
            page = tab()

            def spoil(route):
                data = route.fetch().json()
                route.fulfill(json={**data, "dates": f"{NAME}: {WORDS}"})

            page.route("**/api/insights", spoil)
            page.goto(base + "/#/insights")
            page.get_by_text("This page stopped working").wait_for()
            shot(page, "stopped")
            event = wait_for(1)
            assert where(event).startswith("src/pages/Insights.tsx:"), where(event)
            assert event["tags"] == {"part": "website", "kind": "screen", "page": "insights", "os": "Android 15", "browser": "Chrome 142", "inside": "Instagram", "width": "360"}, event["tags"]
            page.unroute("**/api/insights")
            page.get_by_role("button", name="Reload").click()
            page.get_by_text("Things your twin knows").wait_for()
            drill.ok(f"a page that breaks says so, comes back with Reload, and is reported at {where(event)}")

            # 2. A fault outside drawing, and one that isn't ours.
            page.evaluate("words => setTimeout(() => { throw new Error(words) })", f"{NAME} wrote {WORDS}")
            page.wait_for_timeout(800)
            assert len(taken) == 1, "a browser add-on's error is reported as ours"

            # 3. A deploy while the site was open: the page they go to is gone.
            page.route("**/assets/Settings-*.js", lambda route: route.fulfill(status=404, body="gone"))
            page.evaluate("location.hash = '#/settings'")
            page.get_by_text("This page couldn't load").wait_for()
            shot(page, "gone")
            event = wait_for(2)
            assert "downloaded" in event["exception"]["values"][0]["value"] and event["transaction"] == "settings", event
            page.unroute("**/assets/Settings-*.js")
            page.get_by_role("button", name="Reload").click()
            page.get_by_text(EMAIL).first.wait_for()
            drill.ok("a page that can't be fetched after a deploy says so, and Reload brings it")

            # 4. A browser too old for the site, opened from a link with a secret in it.
            page = tab(signed_in=False)
            page.route("**/assets/index-*.js", lambda route: route.fulfill(content_type="text/javascript", body=f"let x = #'{WORDS}'"))
            page.goto(f"{base}/#reset={TOKEN}")
            page.get_by_text("This browser can't open Soulplex").wait_for()
            shot(page, "too_old")
            event = wait_for(3)
            assert event["tags"]["kind"] == "start" and "can't read our code" in event["exception"]["values"][0]["value"], event
            drill.ok("a browser that can't run the site says what to do, instead of showing the logo for ever")

            # 5. Nothing about the member in what left the phone, or in what left the server.
            assert len(sent) == 3 and len(taken) == 3, (len(sent), len(taken))
            session = member.cookies["soulplex_session"]
            for secret in (NAME, NAME.lower(), EMAIL, WORDS, TOKEN, session, joined.json()["user"]["id"]):
                for body, headers in sent:
                    assert secret not in body, f"the phone sent {secret!r}"
                assert not [1 for x in taken if secret in json.dumps(x)], f"the server passed on {secret!r}"
            assert not [1 for _, headers in sent if "soulplex_session" in headers.get("cookie", "")], "the report carries the sign-in cookie"
            maps = page.request.get(base + "/maps/" + next(f.name for f in (drill.ROOT / "frontend/dist/maps").iterdir()))
            assert maps.status == 404, "the source maps are public"
            drill.ok("no name, address, message, link or cookie left the phone or the server")
            browser.close()
    sentry.shutdown()
    print("PAGE ERRORS PASSED")


if __name__ == "__main__":
    main()
