"""Local fictional two-browser journey. Real HTTP, SQLite, stubbed email, moderation, dialogue and analysis."""

import os, sys, subprocess, tempfile, time, socket, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
out = Path(tempfile.mkdtemp(prefix="sp112-pair-"))
print("Screens", out, flush=True)
with tempfile.TemporaryDirectory() as tmp:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    e = {
        "PATH": os.environ["PATH"],
        "SOULPLEX_SKIP_DOTENV": "1",
        "APP_ENV": "development",
        "DATABASE_URL": "sqlite:///" + tmp + "/two.db",
        "APP_ORIGIN": base,
        "ALLOW_PHOTO_UPLOADS": "0",
        "STATIC_DIR": str(root / "frontend/dist"),
        "AI_API_KEY": "test-key",
        "AI_MODEL": "test-model",
        "SOULPLEX_FIXTURE_PASSWORD": "fixture-password-ok",
        "TEST_INTERRUPTED_DATE": os.environ.get("TEST_INTERRUPTED_DATE", "0"),
    }
    code = f"""
import sys, asyncio, threading, time, os
sys.path.insert(0,'tests')
import app.main as m, app.worker as w, uvicorn
from app.db import init_db,SessionLocal,User
from app.seed import seed
from provider_stub import moderate,interview,run_dialogue,assess
from sqlalchemy import select
m.mail_ready=lambda:True
m.send_auth_email=lambda *a:None
m.moderate=moderate
m.interview=interview
interrupted = False
async def one_interruption(*args):
 global interrupted
 result = await run_dialogue(*args)
 if os.environ["TEST_INTERRUPTED_DATE"] == "1" and not interrupted:
  interrupted = True
  from app import date_lease
  from app.db import Setting
  with SessionLocal() as db:
   db.get(Setting, date_lease.PREFIX + args[-1]).value = str(time.time() - 1)
   db.commit()
   date_lease.recover(db)
 return result
w.run_dialogue=one_interruption
w.assess=assess
init_db()
seed()
with SessionLocal() as db:
 for u in db.scalars(select(User)):
  u.discovery=u.email in ('maya@demo.soulplex.local','arjun@demo.soulplex.local')
  u.auto_accept=False
  if u.discovery: u.face=dict(kind='illustrated',spec=dict(skin=1,hair=2))
 db.commit()
def loop():
 while True:
  try: asyncio.run(w.process_one())
  except Exception as e: print('worker',repr(e),flush=True)
  time.sleep(.3)
threading.Thread(target=loop,daemon=True).start()
uvicorn.run(m.app,host='127.0.0.1',port={port},log_level='warning')
"""
    proc = subprocess.Popen([sys.executable, "-c", code], cwd=root / "backend", env=e)
    try:
        for i in range(120):
            try:
                urllib.request.urlopen(base, timeout=2).close()
                break
            except OSError:
                time.sleep(0.3)
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=os.environ.get("CHROME"),
                args=["--no-sandbox", "--disable-webgl", "--disable-dev-shm-usage"],
            )
            errs = []

            def login(name, width):
                c = browser.new_context(
                    viewport={"width": width, "height": 844},
                    is_mobile=True,
                    has_touch=True,
                    reduced_motion="reduce" if width==320 else "no-preference",
                )
                pg = c.new_page()
                pg.set_default_timeout(30000)
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(base)
                pg.get_by_role("button", name="Sign in", exact=True).first.click()
                pg.locator("input[type=email]").fill(name + "@demo.soulplex.local")
                pg.locator("input[type=password]").fill("fixture-password-ok")
                pg.get_by_role("button", name="Enter Soulplex").click()
                pg.wait_for_url("**/#/home")
                print("PASS login", name, flush=True)
                return pg

            def snap(pg, label):
                pg.screenshot(path=out / (label + ".png"))
                assert pg.evaluate(
                    """() => [document.documentElement,...document.querySelectorAll('.date-panel .panel-scroll,.your-turn,.fidelity-card')].every(el=>el.scrollWidth<=el.clientWidth+1)"""
                ), label

            # Exercise the actual setup command on this disposable database.
            # Capture the generated key only in memory. Never print it or take screenshots here.
            import base64, hashlib, hmac, re
            secret_output = subprocess.check_output(
                [sys.executable, "-m", "app.mfa", "setup", "operator@demo.soulplex.local"],
                cwd=root / "backend", env=e, text=True)
            seed_key = base64.b32decode(re.search(r"secret=([A-Z2-7]+)",secret_output)[1])
            operator = login("operator",390)
            assert operator.request.get(base+"/api/admin").status == 403
            operator.goto(base+"/#/operator")
            field=operator.get_by_label("Six-digit code")
            field.wait_for()
            digest=hmac.digest(seed_key, (int(time.time())//30).to_bytes(8,"big"), hashlib.sha1)
            off=digest[-1]&15
            otp=(int.from_bytes(digest[off:off+4],"big")&0x7fffffff)%1000000
            field.fill(f"{otp:06d}")
            operator.get_by_role("button",name="Confirm",exact=True).click()
            operator.get_by_text("Does the twin sound like its owner?").wait_for()
            assert operator.request.get(base+"/api/admin").status == 200
            operator.context.close()
            print("PASS operator CLI setup, browser verification and gated access",flush=True)
            a = login("maya", int(os.environ.get("WIDTH", "390")))
            b = login("arjun", 360)
            a.get_by_role("button", name="Discover", exact=True).click()
            a.wait_for_timeout(1500)
            a.locator(".person").first.wait_for()
            assert a.locator(".person").count() == 1
            assert "Arjun" not in a.locator(".person").first.inner_text()
            snap(a, "discover")
            assert a.locator(".person select").first.input_value() == "cafe"  # the default can lead to an introduction
            a.get_by_role("button", name="Send on a date").first.click()
            a.wait_for_url("**/#/dates/*")
            date = a.url
            a.get_by_text("Invitation sent to", exact=False).wait_for()
            snap(a, "invitation")
            b.goto(date)
            b.get_by_role("button", name="Accept, let my twin go").click()
            print("PASS anonymous invitation and acceptance", flush=True)
            if os.environ.get("TEST_INTERRUPTED_DATE") == "1":
                a.get_by_text("This date didn't happen").wait_for(timeout=45000)
                assert a.get_by_text("The date was interrupted.", exact=False).count()
                snap(a, "interrupted")
                a.get_by_role("button", name="Try this date again").click()
                a.wait_for_url(lambda url: "/dates/" in url and url != date)
                date = a.url
                a.get_by_text("Invitation sent to", exact=False).wait_for()
                b.goto(date)
                b.get_by_role("button", name="Accept, let my twin go").click()
                print("PASS expired lease, explicit retry and renewed acceptance", flush=True)
            a.get_by_text("Try a reply first").wait_for(timeout=45000)
            a.get_by_text("Try a reply first").click()
            assert a.locator(".reply-note.twin,.dialogue .line").count() == 0
            sent = []
            a.on("request", lambda r: sent.append(r.url + (r.post_data or "")))
            question = a.locator(".reply-note p").first.inner_text()
            # Fictional owner, written independently of the hidden reply.
            draft = next((answer for topic, answer in [
                ("disagreement", "I like to cool off for a bit, then talk it out that day."),
                ("weekend", "A slow coffee, an old bookshop and a long walk."),
                ("need most", "I need someone who can be kind even when we disagree."),
                ("next few years", "I’d love to make a home here and travel a little."),
                ("for hours", "Old films. Want to hear about the last one I saw?"),
                ("chapter", "Starting over in a new city made me more open."),
                ("pace", "I like to take my time. Coffee suits me just fine."),
            ] if topic in question), "I’d need to think for a minute. How about you?")
            marker = draft.split(" ")[2:6]
            marker = " ".join(marker)
            a.locator(".first-reply textarea").fill(draft)
            a.get_by_text("Show my twin’s reply").click()
            a.locator(".reply-note.twin").wait_for()
            a.locator(".first-reply").evaluate("e=>e.scrollIntoView({block:'start'})")
            a.wait_for_timeout(400)
            snap(a, "comparison")
            a.get_by_role("button", name="Clear and play the date").click()
            assert a.get_by_text(draft).count() == 0
            from urllib.parse import unquote_plus
            assert all(marker not in unquote_plus(req) for req in sent)
            assert not a.evaluate(
                "m=>JSON.stringify([localStorage,sessionStorage]).includes(m)", marker
            )
            if a.viewport_size["width"]==320:
                a.get_by_role("button",name="Next message").wait_for()
            else:
                a.get_by_role("button",name="Pause",exact=True).click()
            status=a.locator(".replay-actions [role=status]")
            previous=int(status.inner_text().split()[0])
            a.wait_for_timeout(2300)
            assert int(status.inner_text().split()[0])==previous
            a.get_by_role("button",name="Next message").click()
            assert int(status.inner_text().split()[0])==previous+1
            a.get_by_role("button",name="Resume",exact=True).click()
            print("PASS private comparison, pause, step and resume", flush=True)
            for pg in [a, b]:
                pg.get_by_role("button", name="Skip to the recap").wait_for(
                    timeout=45000
                )
                pg.get_by_role("button", name="Skip to the recap").click()
                pg.get_by_role(
                    "button", name="Share my limited profile if they agree too"
                ).wait_for()
                assert pg.locator(".dialogue .line").count() == 8
            assert a.locator(".date-panel").bounding_box()["y"] < 90
            # The highlighted moment is a line from this date, word for word.
            a.get_by_text("Read the conversation", exact=False).click()
            said = [x.inner_text() for x in a.locator(".dialogue .line p").all()]
            assert a.locator(".moment blockquote").inner_text() in said
            a.locator(".recap-top").scroll_into_view_if_needed()
            snap(a, "recap")
            review = a.locator(".fidelity-card")
            review.get_by_role("button", name="Partly", exact=True).click()
            review.locator(".fidelity-lines summary").click()
            assert review.locator(".fidelity-lines button").count() == 4
            review.locator(".fidelity-lines button").first.click()
            review.locator(".fidelity-lines summary").click()
            review.locator(".fidelity-extra summary").click()
            for i, v in enumerate(["yes", "somewhat", "yes", "yes", "unsure"]):
                review.locator(".fidelity-extra select").nth(i).select_option(v)
            review.locator("h3").evaluate("e=>e.scrollIntoView({block:'start'})")
            a.wait_for_timeout(500)
            snap(a, "review")
            review.locator(".fidelity-better textarea").fill("I joke more than that.")
            review.get_by_text("Save my review").click()
            review.get_by_text("Edit review").wait_for()
            review.locator(".voice-choice summary").click()
            review.locator(".voice-choice select").select_option("direct")
            assert "Saturday afternoon" in review.locator(".tone-example").inner_text()
            review.get_by_text("Use on future dates").click()
            review.locator(".voice-choice summary").wait_for()
            a.wait_for_function(
                "async()=> (await (await fetch('/api/me')).json()).user.studio.voice_adjustment==='direct'"
            )
            assert b.locator(".fidelity-card").get_by_text("Edit review").count() == 0
            review.locator(".voice-choice:not([open]) summary").click()
            review.evaluate("e=>e.scrollIntoView({block:'center'})")
            a.wait_for_timeout(450)
            snap(a, "voice")
            print(
                "PASS WebGL fallback, private review, explicit voice and other session isolation",
                flush=True,
            )
            a.get_by_role(
                "button", name="Share my limited profile if they agree too"
            ).click()
            a.get_by_text(
                "Waiting for them to choose too.", exact=False
            ).first.wait_for()
            assert "Arjun" not in a.locator(".date-head").inner_text()
            b.get_by_role(
                "button", name="Share my limited profile if they agree too"
            ).click()
            for pg in [a, b]:
                meet = pg.get_by_role("button", name="See who it is")
                meet.wait_for(timeout=25000)
                # Nobody's name or photo shows anywhere until they tap.
                hidden = "Arjun" if pg is a else "Maya"
                assert hidden not in pg.locator("#root").inner_text(), hidden
                meet.click()
                pg.get_by_role("button", name="Start a private chat").wait_for(
                    timeout=25000
                )
            snap(a, "mutual-reveal")
            print("PASS replay and mutual reveal", flush=True)
            a.get_by_role("button", name="Start a private chat").click()
            a.get_by_text(
                "Waiting for them to choose too.", exact=False
            ).first.wait_for()
            b.get_by_role("button", name="Start a private chat").click()
            # An idea only fills the box, and Send stays a normal one-line button on the narrowest phones.
            a.locator(".openers button").first.click()
            assert "Our twins both" in a.get_by_label("Message to Arjun").input_value()
            assert b.locator(".bubble").count() == 0
            for pg, width in [(a, 320), (a, 360), (a, 390)]:
                old = pg.viewport_size
                pg.set_viewport_size({"width": width, "height": 844})
                shape = pg.get_by_role("button", name="Send", exact=True).bounding_box()
                assert shape["width"] > shape["height"] * 1.4 and shape["height"] < 60, (width, shape)
                pg.set_viewport_size(old)
            a.get_by_label("Message to Arjun").fill("Hello from the local QA cafe")
            a.get_by_role("button", name="Send", exact=True).click()
            b.get_by_text("Hello from the local QA cafe", exact=True).wait_for(
                timeout=25000
            )
            snap(b, "chat")
            print("PASS mutual chat and message delivery", flush=True)
            a.get_by_role("button", name="Block", exact=True).click()
            a.get_by_role("button", name="Block", exact=True).click()
            b.get_by_label("Message to Maya").wait_for(state="hidden", timeout=25000)
            print("PASS block closes peer chat", flush=True)
            a.locator("nav button, nav a").filter(has_text="My twin").locator("visible=true").first.click()  # may carry a badge
            # A correction waits for approval, then guides the twin without being quoted.
            a.get_by_role("tab", name="Review before sharing").click()
            note = a.locator(".trait.proposed").filter(has_text="I joke more than that.")
            assert "correction" in note.inner_text().lower()
            note.get_by_role("button", name="Teach my twin this").click()
            note.wait_for(state="hidden")
            # "That's me" moves on to the next thing.
            first = a.locator(".learned-card li p").first.inner_text()
            a.locator(".learned-card li").first.get_by_role("button", name="That's me").click()
            a.wait_for_function("t=>document.querySelector('.learned-card li p')?.innerText!==t", arg=first)
            print("PASS correction approved and wording confirmed", flush=True)
            a.get_by_role("tab", name="Things my twin knows").click()
            # Choose a currently non-private fact, then follow THIS fact after reload.
            # Initial memory order varies and an already-private save is disabled.
            target = a.locator(".trait.approved:has(button.vis.shareable), .trait.approved:has(button.vis.twin)").first
            words = target.locator(":scope > p").first.inner_text()
            trait = a.locator(".trait.approved").filter(has=a.get_by_text(words, exact=True))
            assert trait.count() == 1
            trait.locator("button.vis").click()
            trait.locator("select").select_option("private")
            trait.get_by_role("button", name="Keep private").click()
            trait.locator("button.vis.private").wait_for()
            trait.locator("button.vis.private").click()
            panel = a.locator(".memory-scope").first
            panel.locator("select").select_option("shareable")
            panel.evaluate("e=>e.scrollIntoView({block:'center'})")
            a.wait_for_timeout(350)
            snap(a, "memory")
            panel.get_by_role("button", name="Cancel").click()
            a.reload()
            a.get_by_role("tab", name="Things my twin knows").click()
            trait.locator("button.vis.private").wait_for()
            print("PASS explicit memory scope, cancel and reload", flush=True)
            assert not errs, errs
            print("PASS two-session browser complete; screenshots", out, flush=True)
    finally:
        proc.terminate()
        proc.wait(timeout=15)
