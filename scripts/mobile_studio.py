"""Local mobile web journeys. Requires the web build, Python dev packages, Playwright and Chromium."""

import os, sys, time, socket, tempfile, subprocess, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
out = Path(tempfile.mkdtemp(prefix="soulplex-screens-"))


def quick(page, d, tap, nextstep, snap):
    """Quick start: five steps, nothing switched on by itself, and Resume leads to what was left out."""
    nextstep("start with you")
    assert "1 / 5" in d.inner_text()
    d.get_by_label("My age", exact=True).fill("29")
    nextstep("ice")
    tap("Playful, lots of banter")
    tap("Travel")
    assert "Surprise weekend" in d.inner_text()
    nextstep("catches")
    tap("Men")
    tap("Something serious")
    # An interrupted quick start comes back to the same place on the same short path.
    tap("Save and exit")
    d.wait_for(state="hidden")
    page.reload()
    page.goto(page.url.split("#")[0] + "#/agent")
    page.get_by_role("button", name="Resume Twin Studio").click()
    d.locator("h2").filter(has_text="catches").wait_for()
    assert "3 / 5" in d.inner_text(), d.inner_text()[:80]
    nextstep("could you meet")
    tap("Anywhere in my city")
    nextstep("boundaries")
    assert "5 / 5" in d.inner_text()
    assert not d.locator("[role=switch]:checked").count()
    snap("quick-permissions")
    d.locator("[aria-label=Back]").click()
    d.locator("h2").filter(has_text="could you meet").wait_for()
    nextstep("boundaries")
    nextstep("choices are saved")
    snap("quick-saved")
    data = page.evaluate('async()=>await (await fetch("/api/onboarding")).json()')
    assert not any(data["consents"].values()), data["consents"]
    assert data["studio"]["step"] == "story"
    d.locator(".ts-next").click()
    page.reload()
    page.get_by_role("button", name="Resume Twin Studio").click()
    d.locator("h2").filter(has_text="feels like").wait_for()
    assert "3 / 8" in d.inner_text()


def journey(width, base):
    with sync_playwright() as p:
        b = p.chromium.launch(
            executable_path=os.environ.get("CHROME"),
            args=["--no-sandbox", "--disable-webgl", "--disable-dev-shm-usage"],
        )
        c = b.new_context(
            viewport={
                "width": width,
                "height": {320: 600, 390: 844, 360: 740, 1440: 900}.get(width, 850),
            },
            is_mobile=width < 600,
            has_touch=width < 600,
        )
        page = c.new_page()
        page.set_default_timeout(30000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "response",
            lambda r: (
                print("HTTP", r.status, r.url[:100], flush=True)
                if r.status >= 400
                else None
            ),
        )

        def snap(label):
            page.wait_for_timeout(300)
            page.screenshot(path=out / (str(width) + "-" + label + ".png"))
            ok = page.evaluate(
                """() => [...document.querySelectorAll('dialog[open],.ts-scroll,.ts-frame,html')].every(e=>e.scrollWidth<=e.clientWidth+1)"""
            )
            assert ok, label
            print(label, "fit", ok, flush=True)

        try:
            page.goto(base + "/", wait_until="domcontentloaded")
            page.get_by_role("button", name="Create my twin").first.click()
            f = page.locator("form").last
            f.locator("input").first.fill("Asha")
            for i, v in enumerate(["United Arab Emirates", "Dubai", "woman"]):
                f.locator("select").nth(i).select_option(v)
            f.locator("input[type=email]").fill(
                "soul" + str(time.time_ns()) + "@example.org"
            )
            f.locator("input[type=password]").fill("OnlyLocal9!" + str(time.time_ns()))
            f.locator("input[type=checkbox]").check()
            f.locator("button.primary").last.click()
            d = page.locator(".ts-dialog")

            def tap(t):
                d.get_by_role("button", name=t, exact=True).click()

            def show(n):
                d.locator("h2").filter(has_text=n).wait_for()

            def nextstep(n):
                d.locator(".ts-next").click()
                show(n)

            show("coffee")
            snap("welcome")
            if width == 360:
                quick(page, d, tap, nextstep, snap)
                assert not errors, errors
                print("PASS", width, "quick start", flush=True)
                return
            tap("Answer everything · 8 steps")
            show("start with you")
            d.get_by_label("My age", exact=True).fill("17")
            d.locator(".ts-next").click()
            d.get_by_role("alert").wait_for()
            d.get_by_label("My age", exact=True).fill("29")
            snap("basics")
            nextstep("ice")
            if width == 375:
                tap("My own style")
                entry = d.locator(".ts-own input")
                entry.fill("One good question at a time")
                page.set_viewport_size({"width": width, "height": 410})
                snap("keyboard")
                assert d.locator(".ts-next").bounding_box()["y"] < 410
                page.set_viewport_size({"width": width, "height": 844})
                page.route(
                    "**/api/onboarding/page", lambda route: route.abort(), times=1
                )
                d.locator(".ts-next").click()
                d.get_by_role("alert").wait_for()
                assert entry.input_value() == "One good question at a time"
                snap("retry")
                tap("Save and exit")
                d.wait_for(state="hidden")
                page.goto(base + "/#/agent")
                page.reload()
                page.get_by_role("button", name="Resume Twin Studio").click()
                show("ice")
                assert entry.input_value() == "One good question at a time"
                snap("resume")
                tap("My own style")
                nextstep("feels like")
                nextstep("catches")
                tap("Men")
                tap("Something serious")
                nextstep("could you meet")
                tap("Anywhere in my city")
                nextstep("click")
                nextstep("sound like")
                nextstep("remember")
                tap("Clear all")
                nextstep("boundaries")
                assert d.locator(".ts-scope select").count() == 0
                nextstep("choices are saved")
                data = page.evaluate(
                    'async()=>await (await fetch("/api/onboarding")).json()'
                )
                assert not any(data["consents"].values()), data["consents"]
                assert not errors, errors
                print(
                    "PASS interrupted save, keyboard-height resize, refresh, resume, optional skips, no consents",
                    flush=True,
                )
            else:
                tap("Playful, lots of banter")
                tap("Travel")
                d.locator(".ts-sample").scroll_into_view_if_needed()
                snap("voice")
                assert "Surprise weekend" in d.inner_text()
                nextstep("feels like")
                tap("Calm")
                tap("Something outdoors")
                snap("story")
                nextstep("catches")
                tap("Men")
                tap("Something serious")
                snap("people")
                nextstep("could you meet")
                tap("Anywhere in my city")
                snap("reach")
                nextstep("click")
                tap("A quiet café")
                snap("values")
                nextstep("sound like")
                snap("reflection")
                tap("Edit Your voice")
                tap("Direct and clear")
                nextstep("sound like")
                assert "Where would you go next" in d.inner_text()
                nextstep("remember")
                snap("notes")
                tap("Clear all")
                tap("Select all")
                nextstep("boundaries")
                snap("permissions")
                assert not d.locator("[role=switch]:checked").count()
                d.get_by_role("switch", name="Approved details on dates").check()
                d.locator(".ts-scope select").first.select_option("shareable")
                d.locator(".ts-scope").last.scroll_into_view_if_needed()
                snap("share")
                nextstep("choices are saved")
                snap("saved")
                assert d.get_by_text("Waiting for pilot approval").count() == 1
                d.get_by_role("button", name="Keep this look").click()
                d.get_by_text("Appearance chosen").wait_for()
                assert not page.evaluate("async()=> (await (await fetch('/api/me')).json()).user.face.auto || false")
                snap("chosen")
                d.locator(".ts-next").click()
                page.wait_for_timeout(600)
                data = page.evaluate(
                    """async()=>await (await fetch("/api/onboarding")).json()"""
                )
                assert data["studio"]["previewed"]
                assert [
                    a["field_id"]
                    for a in data["answers"]
                    if a["permission_scope"] == "shareable"
                ] == ["S01"]
                assert not data["consents"]["allow_matching"]
                assert not errors, errors
                print("PASS", width, flush=True)
        except:
            print(page.locator("body").inner_text()[-720:], errors[:2], flush=True)
            snap("issue")
            raise
        finally:
            b.close()


if __name__ == "__main__":
    assert (root / "frontend/dist/index.html").is_file(), "Build frontend first"
    with tempfile.TemporaryDirectory() as d:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        environment = {
            "PATH": os.environ["PATH"],
            "SOULPLEX_SKIP_DOTENV": "1",
            "APP_ENV": "development",
            "DATABASE_URL": "sqlite:///" + d + "/disposable.db",
            "APP_ORIGIN": base,
            "STATIC_DIR": str(root / "frontend/dist"),
        }
        code = (
            "import app.main as m, uvicorn; m.mail_ready=lambda:True; m.send_auth_email=lambda *a:None; uvicorn.run(m.app,host='127.0.0.1',port="
            + str(port)
            + ",log_level='warning')"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", code], env=environment, cwd=root / "backend"
        )
        try:
            for i in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("Local server exited")
                try:
                    urllib.request.urlopen(base, timeout=2).close()
                    break
                except OSError:
                    time.sleep(0.2)
            for width in list(map(int, sys.argv[1:])) or [320, 360, 390, 1440, 375]:
                journey(width, base)
        finally:
            proc.terminate()
            proc.wait(timeout=15)
            print("Browser evidence", out)
