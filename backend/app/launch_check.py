"""Is this server set up for real members? python -m app.cli launch-check --email you@example.com

Run it in the web service's shell, after every deploy. It tries the real things: signs in to the mail server and sends one
message to you, asks the AI model for one safety check, asks Hello Minds whether the key works, and reads the worker's
heartbeat. It changes no member's data and prints no key, name or address. scripts/hosted_check.py looks from outside.
"""

import asyncio
import os

from . import alerts, errors, legal
from .db import SessionLocal
from .security import ORIGIN, PRODUCTION
from .version import VERSION


async def _check(email):
    from . import ai, minds, usage
    from .auth_flow import _deliver, invite_only, mail_ready
    from .erasure import clean

    bad = []

    def line(good, what, fix=""):
        print(("PASS  " if good else "FAIL  ") + what + ("" if good or not fix else f": {fix}"), flush=True)
        if not good:
            bad.append(what)
        return good

    line(PRODUCTION, "it runs in production mode", "set APP_ENV=production")
    line(ORIGIN.startswith("https://"), "links in emails point at the https site", "set APP_ORIGIN on both services")
    line(invite_only(), "sign-up needs an invitation", "INVITE_ONLY is 0")
    line(legal.ready(), "the privacy notice and terms say who runs the site", "set SITE_OWNER and CONTACT_EMAIL")

    if line(mail_ready(), "email is set up", "set SMTP_HOST, SMTP_FROM, SMTP_USERNAME and SMTP_PASSWORD"):
        if email:
            try:
                _deliver(email, "Soulplex launch check", "This is the test message from launch-check. If it is in spam, set up SPF, DKIM and DMARC for the sending domain.")
                line(True, "the mail server took a message for you. Check that it arrived, and not in spam")
            except Exception as exc:
                line(False, "the mail server takes messages", type(exc).__name__)
        else:
            print("      Add --email you@example.com to send yourself one.")

    try:
        limit = usage.configured_limit()
        line(bool(limit), f"AI spending stops at {limit or 0:,} tokens a day", "set AI_DAILY_TOKEN_LIMIT")
    except ValueError as exc:
        line(False, "AI spending has a daily limit", str(exc))
    if line(ai.ai_configured(), "the AI model is set up", "set AI_API_KEY and AI_MODEL"):
        try:
            await ai.moderate("A quiet coffee by the sea sounds lovely.")
            line(True, "the AI provider answers safety checks")
        except ai.ProviderError as exc:
            line(False, "the AI provider answers safety checks", str(exc)[:120])

    if minds.builder_enabled():
        found = await minds.doctor()
        line(found["ok"], "Hello Minds accepts the key", f"{found.get('status')} {found.get('code')}")
        print("      Then: minds-check --mind ID, to hear one answer.")
    else:
        print("      Hello Minds is off: Soulplex's own model speaks on every date.")

    with SessionLocal() as db:
        worker = alerts.worker_status(db)
        line(worker["state"] == "ok", "the worker is running", worker["state"])
        line(worker.get("version") == VERSION, f"the worker runs {VERSION} too", f"it runs {worker.get('version')}")
        line(bool(alerts.webhook()), "alerts from the website reach a channel", "set ALERT_WEBHOOK_URL to an https address")
        line(bool(worker.get("alerts")), "alerts from the worker do too", "set ALERT_WEBHOOK_URL on the worker")
        if os.getenv("SENTRY_DSN", "").strip():
            line(errors.test_event(), "Sentry takes reports of broken pages. Check that a test arrived there", "check SENTRY_DSN")
        else:
            print("      Sentry is off: broken pages are reported to the alert channel and the log only.")
        line(all(os.getenv(n, "").strip() for n in ("SAFETY_FIRST", "SAFETY_BACKUP")), "two people read reports", "set SAFETY_FIRST and SAFETY_BACKUP")
        waiting, hours = alerts.reports_waiting(db)
        line(not waiting or hours < alerts.report_hours(), "no report has waited too long", f"the oldest, {hours:.0f} hours")
        try:
            left = sum(clean(db).values())
            line(not left, "nothing is left of deleted accounts", f"{left} rows. Run deletions-clean")
        except ValueError:
            print("      No accounts yet.")
        db.rollback()

    print("\nLAUNCH CHECK PASSED" if not bad else f"\n{len(bad)} to fix.")
    print("""
Only a person can check:
  Alerts   Operator page, Safety, "Send a test alert". Both people see it.
  Backups  Restore last night's backup into a new database once (DEPLOYMENT.md).
  Spending The monthly limit in the AI provider's own dashboard.
  Twins    claims-check, then rehearse, with the real model.""")
    return 1 if bad else 0


def main(email=""):
    return asyncio.run(_check((email or "").strip()))
