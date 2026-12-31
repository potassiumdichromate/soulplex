"""Two strangers use the whole website, each in their own browser: a man on a phone, a woman on a computer.

    pip install playwright aiosmtpd cryptography && python -m playwright install chromium
    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill python scripts/two_people.py [--shots folder]

Both start from an invitation link and only do what the screen offers: sign up, verify the email, set up a twin, teach it
something, date, read the recap, decide apart, meet, talk. Then she blocks him, and he deletes his account. It checks what
each of them sees at every step. The model is a scripted stand-in and an operator's approval is written to the database,
so it says nothing about real conversations. The database it is given is emptied first.
"""

import argparse
import os
import re
from pathlib import Path

import production_drill as drill
from playwright.sync_api import sync_playwright

args = argparse.ArgumentParser()
args.add_argument("--shots", default="")
args = args.parse_args()
PASSWORD = "a long password"
OWN = {"Omar": "Late football on the beach, then karak with whoever is still standing.",
       "Nadia": "Once a year I pick a country I know nothing about and go alone."}
NOTE = "I'd get us lost in the old town and call it a plan."


# On a phone, a notice may never lie over a heading, a field or a button. Looked at five times a second, all the way through.
COVERED = """() => setInterval(() => {
  const seen = window.__under = window.__under || {};
  const now = new Set();
  for (const t of document.querySelectorAll('.toast')) {
    const a = t.getBoundingClientRect();
    for (const e of document.querySelectorAll('h1,h2,h3,button,input,textarea,select')) {
      if (t.contains(e)) continue;
      const b = e.getBoundingClientRect(), x = (Math.max(a.left, b.left) + Math.min(a.right, b.right)) / 2, y = (Math.max(a.top, b.top) + Math.min(a.bottom, b.bottom)) / 2;
      if (a.left + 2 < b.right && b.left + 2 < a.right && a.top + 3 < b.bottom && b.top + 3 < a.bottom && ((p) => p.some((q, i) => t.contains(q) && i < p.indexOf(e)))(document.elementsFromPoint(x, y)))
        now.add((t.innerText + ' over ' + (e.innerText || e.ariaLabel || e.tagName)).replace(/\\s+/g, ' ').slice(0, 160));
    }
  }
  for (const k of Object.keys(seen)) if (!now.has(k)) delete seen[k];
  for (const k of now) if ((seen[k] = (seen[k] || 0) + 1) === 4) window.covered(k);
}, 200)"""


class Member:
    def __init__(self, browser, base, name, gender, phone):
        self.name, self.gender, self.base, self.taps, self.n = name, gender, base, 0, 0
        self.email = name.lower() + "@people.example"
        size = {"width": 390, "height": 760} if phone else {"width": 1366, "height": 768}
        self.page = browser.new_context(viewport=size, is_mobile=phone, has_touch=phone, accept_downloads=True).new_page()
        self.page.set_default_timeout(12000)
        self.errors, self.device = [], "phone" if phone else "computer"
        self.page.on("pageerror", lambda e: self.errors.append(str(e)[:200]))
        self.covered = set()
        if phone:
            self.page.expose_function("covered", self.covered.add)
            self.page.add_init_script(f"({COVERED})()")

    def tap(self, words, within="body"):
        self.page.locator(within).locator("button:visible,[role=tab]:visible,a:visible").filter(has_text=words).first.click()
        self.taps += 1
        self.page.wait_for_timeout(450)

    def sees(self, words, timeout=12000):
        self.page.get_by_text(words).first.wait_for(timeout=timeout)

    def text(self):
        return self.page.locator("body").inner_text()

    def go(self, to):
        self.page.evaluate("to => location.hash = '#/' + to", to)
        self.page.wait_for_timeout(700)

    def shot(self, name):
        wide = self.page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert wide <= 1, f"{self.name}, {name}: {wide} px too wide"
        if args.shots:
            self.n += 1
            Path(args.shots).mkdir(parents=True, exist_ok=True)
            self.page.wait_for_timeout(400)
            self.page.screenshot(path=f"{args.shots}/{self.name.lower()}_{self.n:02d}_{name}.png")

    def get(self, path):
        return self.page.evaluate("async p => (await fetch('/api' + p)).json()", path)


def scene_leads(m, within):
    """A date is two people in a place. Both are drawn large, one line is said at a time, and no message list shows."""
    got = m.page.locator(within + " .sc").evaluate("""e => {const s = e.getBoundingClientRect(), p = [...e.querySelectorAll('.sc-person')].map(x => x.getBoundingClientRect());
        return {n: p.length, share: p.reduce((t, r) => t + r.width * r.height, 0) / (s.width * s.height), tall: s.height, screen: innerHeight, said: e.querySelectorAll('.sc-bubble').length}}""")
    assert got["n"] == 2 and got["share"] > 0.4 and got["said"] == 1 and got["tall"] <= got["screen"], got
    m.page.wait_for_timeout(700)
    pause = m.page.locator(within).get_by_role("button", name="Pause").bounding_box()
    assert pause and pause["y"] + pause["height"] <= got["screen"], f"Pause is off the screen on the {m.device}"
    assert not m.page.locator(within + " .line:visible").count(), "the replay is a message list again"


def visit(m):
    """Someone from a post or a video, without a code: they can ask for one, and they can watch a date."""
    p = m.page
    p.goto(m.base)
    m.shot("front_page")
    m.tap("Create my twin")
    m.sees("Soulplex is by invitation")
    assert p.locator(".sheet input").count() == 0, "it asks about them before saying that a code is needed"
    m.shot("by_invitation")
    m.tap("Request early access", ".sheet")
    p.locator(".sheet input[type=email]").fill("visitor@people.example")
    p.locator(".sheet input[type=checkbox]").check()
    m.tap("Request early access", ".sheet")
    m.sees("You're on the list")
    m.shot("on_the_list")
    m.tap("Watch an example date", ".sheet")
    p.locator(".demo-talk .sc-bubble").wait_for()
    scene_leads(m, ".demo-talk")
    p.wait_for_timeout(1500)
    m.shot("example_playing")
    m.tap("Pause", ".demo-controls")
    held = p.locator(".demo-talk .sc-bubble").inner_text()
    p.wait_for_timeout(6000)
    assert p.locator(".demo-talk .sc-bubble").inner_text() == held, "pause doesn't hold it"
    p.get_by_label("Next message").click()
    assert p.locator(".demo-talk .sc-bubble").inner_text() != held
    m.tap("Skip", ".demo-controls")
    m.sees("They both love a slow Sunday.")
    m.tap("Maybe", ".demo-end")
    m.sees("what a second coffee is for")
    m.shot("example_end")
    m.tap("See what your twin would say", ".demo-end")
    m.sees("Soulplex is by invitation")


def talk(m):
    """Ask your own twin, and put it right."""
    m.go("agent/talk")
    m.tap("What would you tell someone about me?", ".meet-twin")
    m.page.locator(".meet-twin-turn .bubble.assistant").first.wait_for()
    m.sees("That's me")
    m.tap("What don't you know about me yet?", ".meet-twin")
    m.sees("I'd have to ask you")
    m.shot("own_twin")
    m.tap("Let me correct you", ".meet-twin")
    m.page.get_by_label("What would you say instead?").first.fill("I only like football when we win.")
    m.tap("Teach my twin", ".meet-twin")
    m.page.wait_for_timeout(700)
    assert {x["content"]: x["visibility"] for x in m.get("/memories")}["I only like football when we win."] == "private"


def join(m, invite, inbox):
    p = m.page
    p.goto(invite)
    form = p.locator(".sheet")
    form.locator("input").nth(1).fill(m.name)
    for i, choice in enumerate(("United Arab Emirates", "Dubai", m.gender)):
        form.locator("select").nth(i).select_option(label=choice)
        clipped = form.locator("select").nth(i).evaluate("""e => {const c = document.createElement('canvas').getContext('2d'), s = getComputedStyle(e);
            c.font = s.font; return c.measureText(e.selectedOptions[0].text).width > e.clientWidth - parseFloat(s.paddingLeft) - 18}""")
        assert not clipped, f"'{choice}' is cut off on the {m.device}"
    form.locator("input[type=email]").fill(m.email)
    form.locator("input[type=password]").fill(PASSWORD)
    form.locator("input[type=checkbox]").check()
    m.taps += 8
    m.shot("sign_up")
    m.tap("Create my twin", ".sheet")
    m.page.locator(".ts-dialog h2").wait_for()
    token = drill.link(inbox.wait(m.email, "Verify"), "verify")
    tab = p.context.new_page()  # the mail app opens the link somewhere else
    tab.goto(f"{m.base}/#verify={token}")
    tab.get_by_text("verified").first.wait_for()
    tab.close()


def set_up(m, everything, picks, permissions):
    """Taps through setup the way a newcomer does: the obvious answers, then the big button."""
    box = m.page.locator(".ts-dialog")
    m.tap("Answer everything" if everything else "Quick start", ".ts-dialog")
    for _ in range(14):
        m.page.wait_for_timeout(500)
        title = box.locator("h2").first.inner_text()
        if title.startswith("You set the"):
            break
        if box.get_by_label("My age", exact=True).count():
            assert box.get_by_text("From your sign-up").count(), "city and gender are asked twice"
            box.get_by_label("My age", exact=True).fill("29" if m.name == "Nadia" else "31")
        for want in picks:
            option = box.locator("button[aria-pressed]:visible").filter(has_text=want)
            if option.count() and option.first.get_attribute("aria-pressed") != "true":
                option.first.click()
                m.taps += 1
        m.shot("setup")
        box.locator(".ts-next:visible").last.click()
        m.taps += 1
    for label in permissions:
        box.get_by_label(label, exact=True).first.click(force=True)
        m.taps += 1
    if "Approved details on dates" in permissions:
        m.tap("Let my twin mention all", ".ts-dialog")
    m.shot("boundaries")
    m.tap("Save my choices", ".ts-dialog")
    m.sees("I'm your twin")
    m.shot("twin_intro")
    m.tap("Keep this look", ".ts-dialog")


def teach(m):
    """From the hint on the home page to one shareable answer in their own words, and nothing typed is lost."""
    m.go("home")
    m.tap("Choose what it can say")
    p = m.page
    tabs = p.locator(".tabs").first.bounding_box()
    assert 0 <= tabs["y"] < p.viewport_size["height"], "the hint leads to a page where the thing to do is out of sight"
    m.tap(re.compile("questions", re.I), ".tabs")
    m.page.locator(".quickq").get_by_role("button", name="Next question").click()
    m.tap("Other", ".quickq")
    p.locator(".quickq textarea").fill(OWN[m.name])
    p.locator(".quickq label.switch").click()
    m.sees("Your twin can't mention anything yet")
    m.shot("sharing_off")
    m.go("dates")
    m.go("agent/questions")
    p.locator(".quickq").get_by_role("button", name="Next question").click()
    assert p.locator(".quickq textarea").input_value() == OWN[m.name], "the words they typed are gone"
    p.locator(".quickq label.switch").click()
    m.tap("Turn on sharing", ".quickq")
    m.tap("Save", ".quickq")
    p.wait_for_timeout(700)
    known = {x["content"]: x["visibility"] for x in m.get("/memories")}
    assert known.get("On a weeknight: " + OWN[m.name]) == "shareable", known


def main():
    with drill.stage(APP_ENV="development", APP_ORIGIN="http://127.0.0.1:{port}", AI_DAILY_TOKEN_LIMIT="9000000",
                     SITE_OWNER="Example FZ-LLC", CONTACT_EMAIL="privacy@people.example") as (base, inbox, run, _env):
        drill.ORIGIN = base
        links = re.findall(r"http\S+#invite=\S+", run("-m", "app.cli", "invite", "--count", "2", "--links").stdout)
        with sync_playwright() as p:
            chrome = {"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}
            browser = p.chromium.launch(args=["--no-sandbox", "--disable-webgl"], **chrome)
            omar, nadia = Member(browser, base, "Omar", "Man", True), Member(browser, base, "Nadia", "Woman", False)
            stranger = Member(browser, base, "Visitor", "Woman", True)
            visit(stranger)
            assert not stranger.errors, stranger.errors
            assert not stranger.covered, stranger.covered
            stranger.page.context.close()
            drill.ok("a visitor without a code can ask for one, and watch an example date unfold")
            join(omar, links[0], inbox)
            join(nadia, links[1], inbox)
            drill.ok("both sign up from an invitation link and verify their email; no field cuts its text off")
            set_up(omar, False, ["Warm and easy", "Travel", "Women", "Something serious", "Anywhere in my city"], ["Find matches", "Virtual dates"])
            set_up(nadia, True, ["Playful", "Travel", "Men", "Something serious", "Anywhere in my city", "Kindness", "A quiet café"],
                   ["Privacy notice", "Find matches", "Virtual dates", "Approved details on dates"])
            assert "I could talk for hours about travel." in nadia.text()
            nadia.tap("Email me when something happens", ".ts-dialog")
            nadia.tap("Back to Soulplex", ".ts-dialog")
            omar.tap("Back to Soulplex", ".ts-dialog")
            for m in (omar, nadia):
                spec = m.get("/me")["user"]["face"]["spec"]
                assert spec["accessory"] != 2 and spec["hair"] not in (7, 8), spec
            drill.ok("both set up a twin: nothing asked twice, no sign of faith picked for them")
            for m in (omar, nadia):
                m.go("home")
                m.sees("While you wait")
                m.sees("You're all set! We're reviewing your profile.")
                assert "essentials" not in m.text() and "approves each" not in m.text(), "it says twice, or in numbers, that there is nothing to do"
            omar.shot("while_waiting")
            nadia.tap("See what others will see")
            nadia.sees("An illustrated twin")
            assert "Nadia" not in nadia.page.locator(".profile-sheet").inner_text()
            nadia.shot("as_others_see")
            made = run("-c", "from app.db import *; from sqlalchemy import update\nwith SessionLocal() as db:\n db.execute(update(User).values(verified=True)); db.commit()")
            assert not made.returncode, made.stderr
            for m in (omar, nadia):
                m.page.reload()
                m.page.locator(".agent-card").wait_for()
            teach(omar)
            talk(omar)
            drill.ok("he gives his twin something to say in his own words, and what he typed survives another page")

            omar.go("home")
            omar.shot("ready")
            omar.tap("Let my twin explore")
            omar.sees("1 invitation sent. The date starts when they say yes.")
            nadia.sees("invited your twin on a date", 15000)
            assert "Omar" not in inbox.wait(nadia.email, "You have an invitation").get_content()
            nadia.go("home")
            first = nadia.page.locator(".home-left > *").first
            assert "Someone's twin would like to meet yours" in first.inner_text()
            nadia.shot("invited")
            nadia.tap("See the invitation")
            nadia.shot("invitation")
            nadia.tap("Accept, let my twin go")
            omar.sees("Your twin is back", 40000)
            omar.go("home")
            card = omar.page.get_by_role("button", name="Watch it")
            box = card.bounding_box()
            assert box and box["y"] + box["height"] < omar.page.viewport_size["height"], "'Watch it' is out of sight on a phone"
            omar.shot("twin_back")
            drill.ok("an invitation says it is one, reaches her by email too, and 'Watch it' is on his first screen")

            scene = omar.get("/scenes")[0]
            sid = scene["id"]
            lines = [line["text"] for line in scene["output"]["dialogue"]]
            assert len(lines) >= 6 and len(set(lines)) == len(lines), lines
            omar.tap("Watch it")
            omar.tap("Play the date")
            omar.shot("arriving")
            omar.tap("Tap to begin")
            scene_leads(omar, ".date-panel")
            omar.shot("date")
            omar.page.get_by_label("Next message").click()
            assert lines[1] in omar.page.locator(".sc-bubble").inner_text()
            omar.shot("date_answer")
            omar.tap("Skip to the recap")
            omar.page.locator(".recap-top").scroll_into_view_if_needed()
            omar.sees("Where you might differ")
            omar.sees("Your twins have met. Would you like to?")
            omar.shot("recap")
            nadia.go("dates/" + sid)
            nadia.tap("Play the date")
            nadia.tap("Tap to begin")
            scene_leads(nadia, ".date-panel")
            nadia.shot("date")
            nadia.tap("Skip to the recap")
            nadia.page.get_by_text("Read the conversation").click()
            assert nadia.page.locator(".transcript .line:visible").count() == len(lines), "the written conversation isn't there afterwards"
            drill.ok(f"the date plays: {len(lines)} lines, none said twice")

            nadia.page.get_by_label("A note for them (optional)").fill(NOTE)
            nadia.tap("Share my limited profile")
            nadia.sees("Waiting for them to choose too")
            omar.page.wait_for_timeout(3500)
            assert "old town" not in omar.text() and "said yes" not in omar.text(), "her answer shows before his"
            omar.tap("Share my limited profile")
            omar.sees("You both said yes.")
            assert "shows only if they choose to share too" not in omar.text(), "a notice says the opposite of what happened"
            assert "Nadia" not in omar.text() and "old town" not in omar.text()
            omar.shot("both_said_yes")
            nadia.sees("See who it is", 6000)
            omar.tap("See who it is")
            omar.sees("Nadia left you a note")
            omar.sees(NOTE)
            omar.shot("meets_her")
            nadia.tap("See who it is")
            nadia.sees("Omar, 31")
            nadia.shot("meets_him")
            drill.ok("both decide apart, both learn the same thing within seconds, and her note reaches him")

            omar.tap("Start a private chat")
            nadia.sees("Omar chose to start a private chat", 6000)
            nadia.tap("Start a private chat")
            words = nadia.page.get_by_label("Message to Omar")
            words.fill("Karak after football? You had me at karak.")
            nadia.go("home")
            nadia.go("dates/" + sid)
            assert nadia.page.get_by_label("Message to Omar").input_value(), "a half-written message is gone"
            nadia.tap("Send")
            omar.sees("You had me at karak", 7000)
            omar.page.get_by_label("Message to Nadia").fill("Deal. You pick the country, I pick the karak place.")
            omar.page.context.set_offline(True)
            omar.tap("Send")
            omar.sees("Connection lost", 9000)
            assert omar.page.get_by_label("Message to Nadia").input_value(), "a message that wasn't sent is gone"
            omar.shot("offline")
            omar.page.context.set_offline(False)
            omar.page.wait_for_timeout(3000)
            omar.tap("Send")
            nadia.sees("I pick the karak place", 7000)
            omar.shot("chat")
            nadia.shot("chat")
            drill.ok("the chat opens for both, arrives in seconds, and a lost connection loses no words")

            nadia.tap("Block", ".safety")
            nadia.tap("Block", ".confirm-inline")
            omar.page.wait_for_timeout(6000)
            assert not omar.page.get_by_label("Message to Nadia").count(), "he can still write after the block"
            assert "blocked you" not in omar.text().lower()
            omar.shot("after_block")
            nadia.go("settings")
            nadia.sees("Blocked members")
            nadia.shot("blocked")
            drill.ok("a block closes the chat on his screen within seconds, without telling him why")

            omar.go("settings")
            omar.shot("settings")
            danger = omar.page.locator(".danger-zone")
            danger.locator("input").first.fill(PASSWORD)
            if danger.locator("input").count() > 1:
                danger.locator("input").nth(1).fill("DELETE")
            danger.get_by_role("button", name="Delete").first.click()
            omar.page.wait_for_timeout(700)
            again = omar.page.get_by_role("button", name=re.compile("delete", re.I))
            if omar.page.locator(".danger-zone").count() and again.count():
                again.last.click()
            omar.sees("Create my twin", 12000)
            omar.shot("gone")
            left = run("-c", "from app.db import *; from sqlalchemy import select\nfrom app.erasure import clean\nwith SessionLocal() as db:\n print([u.name for u in db.scalars(select(User))], clean(db))")
            assert left.stdout.strip() == "['Nadia'] {}", left.stdout + left.stderr[-400:]
            nadia.page.reload()
            nadia.page.locator(".shell").wait_for()
            assert "Omar" not in nadia.text()
            drill.ok("he deletes his account: nothing of him is left, and her side still works")
            assert not omar.errors and not nadia.errors, (omar.errors, nadia.errors)
            assert not omar.covered, omar.covered
            browser.close()
            print(f"Taps and fields: Omar {omar.taps}, Nadia {nadia.taps}")
    print("TWO PEOPLE PASSED")


if __name__ == "__main__":
    main()
