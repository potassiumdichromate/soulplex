"""The privacy notice and the terms, at /privacy and /terms.

Written from what the code does (docs/PRIVACY_REVIEW.md). It is a plain-language draft: a lawyer still has to approve it
before anyone is invited. Plain pages without scripts, so they open in any browser, in a mail app and before signing in.

SITE_OWNER     the company or person who runs the site and answers for members' data
CONTACT_EMAIL  where members write about their data, a problem or an appeal
HOSTED_BY      who hosts it and where (render.yaml fills this in)

Change VERSION whenever the meaning of a page changes: each sign-up records the version that was shown.
"""

import html
import os
import re

VERSION = "2026-12-31"
SHOWN = "31 December 2026"


def owner():
    return os.getenv("SITE_OWNER", "").strip()[:120]


def contact():
    address = os.getenv("CONTACT_EMAIL", "").strip()
    return address if re.fullmatch(r"[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+", address) else ""


def ready():
    return bool(owner() and contact())


def _who():
    return html.escape(owner()) or "the team that invited you"


def _write():
    address = html.escape(contact())
    return f'<a href="mailto:{address}">{address}</a>' if address else "the person who invited you"


def _model():
    """Whoever really gets the text with these settings."""
    if os.getenv("AI_PROVIDER", "").strip().lower() == "0g":
        return "0G and OpenAI" if os.getenv("MODERATION_API_KEY", "").strip() else "0G"
    base = os.getenv("AI_BASE_URL", "").strip()
    return "OpenAI" if not base or "//api.openai.com" in base else html.escape(re.sub(r"^https?://|[:/].*$", "", base)) + " and OpenAI"


STYLE = """body{margin:0;background:#fbf5fb;color:#2a1d3d;font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:680px;margin:0 auto;padding:28px 20px 72px}h1{font:500 34px/1.2 Georgia,serif;margin:28px 0 6px}
h2{font:500 22px/1.3 Georgia,serif;margin:34px 0 6px}p,ul{margin:8px 0}ul{padding-left:22px}li{margin:6px 0}
a{color:#6b2fa0}nav{display:flex;flex-wrap:wrap;gap:4px 20px}nav a{display:inline-block;padding:10px 0}.when{color:#66597a}"""


def _page(title, body):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Soulplex</title><link rel="icon" type="image/png" href="/favicon.png"><style>{STYLE}</style></head>
<body><main><nav><a href="/">Soulplex</a><a href="/privacy">Privacy</a><a href="/terms">Terms</a></nav>
<h1>{title}</h1><p class="when">Last updated {SHOWN}. This is an invite-only pilot.</p>
{body}
</main></body></html>"""


def privacy():
    from . import errors
    from .early_access import KEEP_DAYS as ASK_DAYS
    from .erasure import keep_days

    voice = "<li>Voice notes, if you record one, to turn them into text.</li>" if os.getenv("TRANSCRIBE_MODEL", "").strip() else ""
    reports = html.escape(errors.receiver())
    reports = f"<li>{reports}, to collect those reports of pages that broke.</li>" if reports else ""
    hosted = html.escape(os.getenv("HOSTED_BY", "").strip()[:120]) or "our hosting company"
    return _page("Privacy notice", f"""
<p>Soulplex is run by {_who()}. For anything about your data, write to {_write()}.</p>
<h2>What we keep</h2>
<ul><li>Your account: email, a scrambled password, name, age, gender, city, who you want to meet and what you are looking for.</li>
<li>What you tell your twin, the answers you approve, and your choices about what may be shared.</li>
<li>Your twin's dates, what each of you decided, and messages in a private chat you both opened.</li>
<li>If you ask for an invitation: your email address, until you join, or for {ASK_DAYS} days.</li>
<li>Blocks and reports, and a simple record of actions such as signing in. It holds no message text.</li>
<li>If a page breaks: which page, where in our code, and the kind of phone and browser. Not who you are, and nothing you wrote.</li></ul>
<p>Who you want to meet can say something about your sexual orientation. We use it only to find people who fit you both ways.</p>
<h2>Why</h2>
<p>To run your account, let your twin go on dates, introduce people who both agree, keep members safe and see whether the
pilot works. We don't sell your data or show ads. Matching, dates, sharing and research are separate choices. They start
off, and you can change them in Settings.</p>
<h2>What other members see</h2>
<p>At first, only your illustrated twin: a made-up name, your city, what you are looking for, and what you allowed it to
say. Every member sees the same twin, so two people who compare notes can tell they met the same one. Your name, age and
profile show only after you both choose to share. A chat opens only after you both choose that too.</p>
<h2>Who helps us run it</h2>
<ul><li>{_model()}, for the AI: facts your twin may use, the words of dates, and messages checked for safety.</li>{voice}
<li>Hello Minds, only if you allow it: the facts your twin may share, and its dates.</li>
<li>Our email service: your address and the emails we send you.</li>{reports}
<li>{hosted}, where the site and its database run.</li></ul>
<p>These companies may work outside the country you live in.</p>
<h2>Who on our team can look</h2>
<p>A small number of operators approve accounts and read reports. When someone reports a problem, they can see the names
and emails of the two people involved. They look at a private chat only when a report is about it.</p>
<h2>How long</h2>
<ul><li>Your account and everything in it: until you delete it. It then goes from the live site at once.</li>
<li>Backups: up to {keep_days()} days after that. If we ever restore one, we delete your account from it again.</li>
<li>Reports about a member: these stay after that member leaves, to protect others.</li>
<li>Hello Minds can't erase what it has learned. We tell it to forget you and switch your twin off there.</li></ul>
<h2>Your choices</h2>
<p>In Settings you can download your data, correct it, withdraw a choice, see and undo your blocks, or delete your
account. You can also write to {_write()}. Someone who has already seen your profile may remember it.</p>
<h2>Cookies</h2>
<p>We use only what the site needs: to keep you signed in, to sign you out safely, and to remember small settings on your
device. No advertising or tracking cookies.</p>
<h2>Changes</h2>
<p>If we change something important here, we will tell you before it applies to you.</p>""")


def terms():
    return _page("Terms", f"""
<p>These are the rules for using Soulplex, run by {_who()}. By creating an account you agree to them.</p>
<h2>Who can join</h2>
<p>Adults of 18 or over, with an invitation, one account each. Your details must be true and your own. We approve each
account before it can date, and we may ask to speak to you first. Approval is not a background check.</p>
<h2>What your twin is</h2>
<p>Your twin is an AI. It speaks from what you approved, and it can still get things wrong. What a twin says is not a
promise from the person behind it, and a good date between twins doesn't mean that two people will get on.</p>
<h2>How to behave</h2>
<ul><li>No harassment, threats, hate, sexual pressure or requests for money.</li>
<li>Don't pretend to be someone else, and don't tell your twin private things about other people.</li>
<li>Don't share or publish what another member told you here.</li>
<li>Don't try to break, copy or overload the site.</li></ul>
<h2>Staying safe</h2>
<p>You can block or report anyone. We read reports, but we are not an emergency service: if you are in danger, call your
local emergency number. If you meet someone, choose a public place and tell a friend.</p>
<h2>If something goes wrong</h2>
<p>We can pause or remove an account that breaks these rules or puts someone at risk. If you think we got it wrong, write
to {_write()} and a person will look again.</p>
<h2>It's a pilot</h2>
<p>Soulplex is free while we test it. It may change, stop for a while or end. You keep what you write, and you let us use
it to run your twin. You can leave at any time in Settings. Nothing here takes away rights the law gives you.</p>
<p>See also the <a href="/privacy">privacy notice</a>.</p>""")
