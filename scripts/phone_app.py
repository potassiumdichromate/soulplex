"""Two strangers use the phone app at /app, each on their own phone, from the invitation to a chat and a deleted account.

    pip install playwright aiosmtpd cryptography && python -m playwright install chromium
    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill python scripts/phone_app.py [--shots folder]

Both open the site's ordinary address and links, as they stand in emails, and must end up in the app. A visitor without
a code can ask for one, a computer stays on the full site, and a screen that breaks says so and is reported. The model is
a scripted stand-in and an operator's approval is written to the database. The database it is given is emptied first.
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

import production_drill as drill
from playwright.sync_api import sync_playwright

args = argparse.ArgumentParser()
args.add_argument("--shots", default="")
args = args.parse_args()
PASSWORD = "a long password"
NOTE = "I'd get us lost in the old town and call it a plan."
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Mobile Safari/537.36"


phones = []


class Phone:
    def __init__(self, browser, base, name, gender="", agent=IPHONE, width=390):
        self.name, self.gender, self.base, self.n = name, gender, base, 0
        self.email = name.lower() + "@people.example"
        self.page = browser.new_context(user_agent=agent, viewport={"width": width, "height": 760}, is_mobile=True, has_touch=True, accept_downloads=True).new_page()
        self.page.set_default_timeout(15000)
        self.errors, self.refused = [], []
        phones.append(self)
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:300]))
        self.page.on("response", lambda r: self.refused.append(f"{r.status} {r.request.method} {r.url.replace(base, '')}") if r.status >= 400 else None)

    def button(self, words, role="button"):
        return self.page.get_by_role(role, name=words, exact=isinstance(words, str)).filter(visible=True)

    def tap(self, words, role="button"):
        self.button(words, role).last.click()
        self.page.wait_for_timeout(200)

    def sees(self, words, timeout=15000):
        self.page.get_by_text(words).filter(visible=True).first.wait_for(timeout=timeout)

    def fill(self, label, words):
        self.page.get_by_label(label, exact=True).filter(visible=True).last.fill(words)

    def text(self):
        return self.page.locator("body").inner_text()

    def at(self, path, timeout=15000):
        self.page.wait_for_url(re.compile(re.escape(self.base + path) + r"(\?|$)"), timeout=timeout)

    def at_replay(self):
        self.page.wait_for_url(re.compile(r"/app/date/[\w-]+/replay"))

    def go(self, path):
        self.page.goto(self.base + path)

    def get(self, path):
        return self.page.evaluate("async p => (await fetch('/api' + p)).json()", path)

    def shot(self, name):
        wide = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert wide <= 1, f"{self.name}, {name}: {wide} px too wide"
        if args.shots:
            self.n += 1
            Path(args.shots).mkdir(parents=True, exist_ok=True)
            self.page.wait_for_timeout(500)
            self.page.screenshot(path=f"{args.shots}/{self.name.lower()}_{self.n:02d}_{name}.png")


def visit(m):
    m.go("/")
    m.at("/app/welcome")
    m.shot("welcome")
    m.tap("Create my twin")
    m.sees("Soulplex is by invitation")
    assert not m.page.locator("input:visible").count(), "it asks about them before saying that a code is needed"
    m.shot("by_invitation")
    m.tap("Request early access")
    m.fill("Email", "visitor@people.example")
    m.tap(re.compile("^I am 18 or older"), "checkbox")
    m.shot("early_access")
    m.tap("Request early access")
    m.sees("You're on the list")
    m.tap("Watch an example date")
    m.at("/app/demo")
    m.sees("Two cappuccinos, please.")
    m.shot("example")
    m.go("/app/account")
    m.tap("I already have an invitation")
    assert m.button("Continue").last.is_disabled()
    details(m, "not-a-real-code")
    m.sees("This invite code isn't valid.")
    assert m.page.get_by_label("Email", exact=True).filter(visible=True).input_value() == m.email, "what they typed is gone"
    m.shot("wrong_code")


def details(m, code=""):
    """The four steps of signing up."""
    if code:
        m.fill("Invitation code", code)
    m.fill("Email", m.email)
    m.fill("Create a password", PASSWORD)
    m.shot("sign_up")
    m.tap("Continue")
    m.fill("First name or nickname", m.name)
    m.fill("Your age", "31")
    m.tap("Continue")
    m.tap(re.compile(f"^(I am a |A )?{m.gender}$", re.I))
    m.tap("Choose your city")
    m.tap("Dubai")
    m.shot("about")
    m.tap("Continue")
    assert m.page.get_by_role("link", name="terms").count() and m.page.get_by_role("link", name="privacy notice").count(), "they agree to terms they can't open"
    m.tap(re.compile("^I am 18 or older"), "checkbox")
    m.shot("consent")
    m.tap("Create account")


def join(m, invite, inbox):
    m.page.goto(invite)
    m.at("/app/account")
    m.sees("Filled in from your invitation.")
    assert "invite=" not in m.page.url, "the code stays in the address"
    details(m)
    m.at("/app/setup/look")
    m.shot("look")
    token = drill.link(inbox.wait(m.email, "Verify"), "verify")
    tab = m.page.context.new_page()  # the mail app opens the link somewhere else
    tab.goto(f"{m.base}/#verify={token}")
    tab.get_by_text("verified").first.wait_for()
    assert tab.url.startswith(m.base + "/app/") and token not in tab.url
    tab.close()


def set_up(m, seeking, nth):
    """The nth answer to everything else, so that the two have different things to say."""
    m.tap("Continue")
    m.at("/app/setup/customise")
    m.shot("customise")
    m.tap("Continue")
    m.at("/app/setup/teach")
    m.sees("Save & exit")
    asked = []
    heading = m.page.get_by_role("heading").filter(visible=True).last
    for _ in range(16):
        for _ in range(50):  # until the next question, or the next page, is there
            m.page.wait_for_timeout(100)
            title = heading.inner_text() if heading.count() else ""
            if "/setup/teach" not in m.page.url or (title and title not in asked[-1:]):
                break
        m.page.wait_for_timeout(400)  # the next page is drawn a moment before the address changes
        if "/setup/teach" not in m.page.url:
            break
        assert title not in asked, f"asked twice: {title}"
        asked.append(title)
        m.shot("teach")
        choices = [b.get_attribute("aria-label") for b in m.page.get_by_role("button").filter(visible=True).all()]
        choices = [c for c in choices if c and c not in ("Back", "Save & exit", "Skip", "Next")]
        want = next((w for w in (seeking, "Something serious", "Anywhere in my city") if w in choices), None)
        if m.button("Next").count():
            if any("age" in c for c in choices):
                m.tap(want or "Close by, in my city")
            m.tap("Next")
        else:
            m.tap(want or choices[nth])
    m.at("/app/setup/mention")
    assert len(asked) == 11, asked
    m.sees("What may I mention?")
    for card in m.page.get_by_role("button", name=re.compile("Private")).filter(visible=True).all()[:3]:
        card.click()
        m.page.wait_for_timeout(250)
        m.tap(re.compile("^Shareable"), "radio")
    m.shot("mention")
    m.tap("Next")
    m.at("/app/setup/permission")
    for label in ("Find people for me", "Go on virtual dates"):
        m.tap(re.compile("^" + label), "switch")
    m.tap(re.compile("^I understand how"), "checkbox")
    m.shot("permission")
    m.tap("Yes, go on dates for me")
    m.at("/app/setup/ready")
    m.shot("ready")
    m.tap("Enter my world")
    m.at("/app/world")


def watch(m):
    m.at_replay()
    m.shot("replay")
    m.tap("Pause")
    at = int(re.search(r"(\d) / \d", m.text())[1])
    m.tap("Next line")
    m.sees(re.compile(rf"^{at + 1} / \d"))
    m.tap("Skip to the end")
    m.sees(re.compile("Decide"))
    m.shot("recap")


def decide(m, note=""):
    m.tap("Decide")
    m.sees("Your turn")
    if note:
        m.fill("A line in your own words (optional)", note)
    m.shot("decide")
    m.tap("Share my limited profile if they agree too")
    m.sees("Did your twin sound like you?")
    m.tap("Yes")


def breaks(browser, base):
    """A screen of the app whose code fails: it says so, offers a way on, and the team hears where. Nothing about the member."""
    m = Phone(browser, base, "Broken")
    m.go("/app/welcome")
    m.sees("Create my twin")
    m.page.route(re.compile(r"/app/_expo/static/js/web/demo-"), lambda r: r.abort())
    with m.page.expect_request("**/api/page-error") as sent:
        m.tap("Watch one first")
    m.sees("This page couldn't load")
    m.sees("Reload")
    m.shot("broken")
    body = json.loads(sent.value.post_data)
    assert body["kind"] == "screen" and body["what"] == "download" and "cookie" not in {k.lower() for k in sent.value.headers}, body
    m.page.unroute_all()
    m.tap("Reload")
    m.tap("Watch one first")
    m.sees("Two cappuccinos, please.")


def too_old(browser, base):
    """The app's scripts never arrive, or the browser can't read them: words instead of "Waking up the island" for ever."""
    m = Phone(browser, base, "Old")
    m.page.route(re.compile(r"/app/_expo/static/js/web/.*\.js"), lambda r: r.fulfill(body="let let = 1;", content_type="text/javascript"))
    with m.page.expect_request("**/api/page-error") as sent:
        m.go("/app/")
    m.page.get_by_role("alert").wait_for()
    assert "Waking up" not in m.text(), m.text()
    m.shot("too_old")
    assert json.loads(sent.value.post_data)["kind"] == "start"


def everyone(browser, base, inbox, run, links):
    stranger = Phone(browser, base, "Visitor", "Woman", width=320)
    visit(stranger)
    assert not stranger.errors, stranger.errors
    stranger.page.context.close()
    drill.ok("a phone lands in the app; without a code they can ask for one, and a wrong code says so and keeps what they typed")
    omar, nadia = Phone(browser, base, "Omar", "Man", ANDROID, 412), Phone(browser, base, "Nadia", "Woman")
    join(omar, links[0], inbox)
    join(nadia, links[1], inbox)
    drill.ok("both sign up from the invitation link, and the link in the email verifies them")
    set_up(omar, "Women", 0)
    set_up(nadia, "Men", 1)
    drill.ok("both set up a twin; no question comes twice")
    for m in (omar, nadia):
        m.sees("We're reviewing your profile")
        assert "Your twin is ready" not in m.text()
    omar.shot("while_waiting")
    made = run("-c", "from app.db import *; from sqlalchemy import update\nwith SessionLocal() as db:\n db.execute(update(User).values(verified=True)); db.commit()")
    assert not made.returncode, made.stderr
    for m in (omar, nadia):
        m.go("/")
        m.at("/app/world")
        m.sees("Your twin is ready")
    omar.shot("world")
    drill.ok("while the team reviews a profile it says so, and the site's address opens the app at their own island")

    omar.tap("People", "tab")
    omar.at("/app/people")
    omar.sees("Everyone here is an anonymous twin.")
    assert "Nadia" not in omar.text()
    omar.shot("people")
    omar.tap("Send my twin")
    omar.tap(re.compile("Coffee Date"), "radio")
    omar.shot("islands")
    omar.tap("Send invitation")
    omar.sees("Invitation sent")
    omar.shot("sent")
    sid = omar.get("/scenes")[0]["id"]
    nadia.sees("invited yours", 20000)
    nadia.shot("invited")
    nadia.go("/#/dates/" + sid)  # what an email about it links to
    nadia.at("/app/invite/" + sid)
    nadia.shot("invitation")
    nadia.tap("Let my twin go")
    drill.ok("an anonymous invitation goes out for a café date, and the link in an email opens it in the app")

    for _ in range(60):
        scene = omar.get("/scenes")[0]
        if scene["status"] == "completed":
            break
        time.sleep(1)
    lines = [line["text"] for line in scene["output"]["dialogue"]]
    assert len(lines) >= 6 and len(set(lines)) == len(lines), lines
    omar.sees("Watch the replay", 20000)
    omar.tap("Watch the replay")
    watch(omar)
    nadia.go("/#/dates/" + sid)
    nadia.tap("Watch the replay")
    watch(nadia)
    decide(nadia, NOTE)
    nadia.sees("If Twin")
    nadia.shot("waiting")
    omar.page.wait_for_timeout(3000)
    assert "old town" not in omar.text() and not omar.get("/scenes")[0]["other"]["contribution"], "her answer shows before his"
    decide(omar)
    omar.at(f"/app/date/{sid}/mutual")
    omar.sees(re.compile("Nadia"))
    omar.sees(re.compile("old town"))
    omar.shot("meets_her")
    nadia.sees(re.compile("Omar"), 20000)
    drill.ok(f"the date plays ({len(lines)} lines), both decide apart, and only then do they learn who it is and read the note")

    omar.tap("Start a private chat")
    nadia.go(f"/app/date/{sid}/mutual")
    nadia.shot("meets_him")
    nadia.tap("Start a private chat")
    nadia.at("/app/chat/" + sid)
    nadia.page.get_by_label("Message Omar").filter(visible=True).fill("Karak after football?")
    nadia.tap("Send")
    omar.tap("Open the chat")
    omar.sees("Karak after football?")
    omar.page.get_by_label("Message Nadia").filter(visible=True).fill("Deal. You pick the country, I pick the karak place.")
    omar.page.context.set_offline(True)
    omar.tap("Send")
    omar.page.wait_for_timeout(1500)
    omar.shot("offline")
    assert "Deal." in omar.text() + omar.page.get_by_label("Message Nadia").filter(visible=True).input_value(), "a message that wasn't sent is gone"
    omar.page.context.set_offline(False)
    omar.page.wait_for_timeout(1500)
    if omar.page.get_by_label("Message Nadia").filter(visible=True).input_value():
        omar.tap("Send")
    nadia.sees("I pick the karak place", 15000)
    nadia.shot("chat")
    drill.ok("the chat opens for both, and a lost connection loses no words")

    nadia.tap("Report or block")
    nadia.tap(re.compile("^Block Omar"))
    nadia.tap("Block Omar")
    omar.sees("This chat is closed", 20000)
    assert "blocked you" not in omar.text().lower()
    omar.shot("after_block")
    drill.ok("a block closes the chat on his phone, without telling him why")

    omar.go("/app/settings")
    omar.shot("settings")
    omar.go("/app/settings/account")
    omar.tap(re.compile("^Delete my account"))
    omar.fill("Your password", PASSWORD)
    omar.fill("Type DELETE to confirm", "DELETE")
    omar.shot("delete")
    omar.tap("Delete forever")
    omar.at("/app/welcome")
    left = run("-c", "from app.db import *; from sqlalchemy import select\nfrom app.erasure import clean\nwith SessionLocal() as db:\n print([u.name for u in db.scalars(select(User))], clean(db))")
    assert left.stdout.strip() == "['Nadia'] {}", left.stdout + left.stderr[-400:]
    drill.ok("he deletes his account: nothing of him is left")

    nadia.go("/?site=once#/operator")
    assert "/app" not in nadia.page.url
    nadia.go("/")
    nadia.at("/app/world")
    nadia.go("/app/settings")
    nadia.tap(re.compile("^Open the full site"))
    nadia.page.wait_for_url(re.compile(r"/\?site=full"))
    nadia.page.locator(".shell").wait_for()
    nadia.go("/")
    nadia.page.locator(".shell").wait_for()
    assert "/app" not in nadia.page.url, "their choice of the full site is forgotten"
    nadia.go("/?site=app")
    nadia.at("/app/world")
    desk = browser.new_context(viewport={"width": 1366, "height": 768}).new_page()
    desk.goto(base + "/")
    desk.get_by_text("Create my twin").first.wait_for()
    assert "/app" not in desk.url
    drill.ok("the full site is one tap away and remembered, and computers never leave it")
    for m in (omar, nadia):
        assert not m.errors, (m.name, m.errors)
        assert not [r for r in m.refused if not re.match(r"40[134] ", r)], m.refused
    breaks(browser, base)
    too_old(browser, base)
    drill.ok("a screen that breaks, and a browser that can't start the app, say so and are reported")


def main():
    with drill.stage(APP_ENV="development", APP_ORIGIN="http://127.0.0.1:{port}", AI_DAILY_TOKEN_LIMIT="9000000", MOBILE_WEB="1", MOBILE_WEB_REDIRECT="1",
                     SITE_OWNER="Example FZ-LLC", CONTACT_EMAIL="privacy@people.example") as (base, inbox, run, _env):
        drill.ORIGIN = base
        links = re.findall(r"http\S+#invite=\S+", run("-m", "app.cli", "invite", "--count", "2", "--links").stdout)
        with sync_playwright() as p:
            chrome = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-webgl"], **chrome)
            try:
                everyone(browser, base, inbox, run, links)
            except Exception:
                for m in phones:
                    if not m.page.is_closed():
                        print(f"--- {m.name} is at {m.page.url.split('#')[0]}, refused: {m.refused[-4:]}, errors: {m.errors[-2:]}\n" + " | ".join(m.text().split("\n"))[-900:])
                raise
            browser.close()
    print("PHONE APP PASSED")


if __name__ == "__main__":
    main()
