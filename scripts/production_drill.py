"""The whole pilot journey in production mode, with real processes, a real PostgreSQL server and real SMTP.

    pip install aiosmtpd cryptography
    TEST_DATABASE_URL=postgresql+psycopg://user@localhost:5432/soulplex_drill python scripts/production_drill.py

It starts the API and the worker exactly as the containers do (APP_ENV=production), a mail server that requires
STARTTLS, and a scripted stand-in for the AI provider. Two made-up adults sign up by invite, verify their email, recover
a password, are approved by an operator with two-step sign-in, and go from a twin date to a private chat, then
unsubscribe. The database it is given is emptied first: never point it at a real one.

It does not prove the hosted service: Render or Docker, your domain and TLS, your mail provider's delivery and spam
placement, or a real model. LIVE_TEST_SCRIPT.md covers those.
"""

import base64
import datetime as dt
import hashlib
import hmac
import http.server
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from email import message_from_bytes, policy
from pathlib import Path

import httpx
from aiosmtpd.controller import Controller
from aiosmtpd.smtp import SMTP, AuthResult, LoginPassword
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://drill.soulplex.test"
DB = os.environ.get("TEST_DATABASE_URL", "")
if not DB.startswith("postgresql") or not re.search(r"(test|drill)", DB.rsplit("/", 1)[-1]):
    raise SystemExit("Set TEST_DATABASE_URL to an empty PostgreSQL database whose name contains test or drill.")
started = time.monotonic()


def ok(what):
    print(f"PASS {time.monotonic() - started:5.1f}s  {what}", flush=True)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def certificate(folder):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    (folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / "key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(folder / "cert.pem"), str(folder / "key.pem")


class Inbox:
    def __init__(self):
        self.mail = []

    async def handle_DATA(self, server, session, envelope):
        assert session.ssl, "mail arrived without TLS"
        self.mail.append((envelope.rcpt_tos[0], message_from_bytes(envelope.content, policy=policy.default)))
        return "250 OK"

    def wait(self, address, subject, seconds=30):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            for i, (to, message) in enumerate(self.mail):
                if to == address and subject in message["Subject"]:
                    self.mail.pop(i)
                    return message
            time.sleep(0.1)
        raise AssertionError(f"No email '{subject}' for {address}. Waiting: {[(t, m['Subject']) for t, m in self.mail]}")


REACTIONS = (
    "What a good table this is.", "That surprised me a little. In a good way.", "Go on, what happens next?",
    "Would you do it again tomorrow?", "You said that so calmly.", "That's a better answer than the one planned here.",
    "The people at the next table are listening, by the way.", "That one is worth taking home.",
)


class Model(http.server.BaseHTTPRequestHandler):
    """Answers the way an OpenAI-compatible provider does. Once, a twin makes something up, and must be stopped."""

    invented = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ask = json.loads(body["messages"][1]["content"])
        if "turn" in ask:
            # A fact that hasn't come up, and after that a small reaction: never the same line twice.
            facts = [f for f in ask["your_facts"] if f["id"] in ask["not_mentioned_yet"]]
            text, ids = (facts[0]["content"], [facts[0]["id"]]) if facts else (REACTIONS[ask["turn"] % len(REACTIONS)], [])
            if ask["turn"] == 4 and not Model.invented:
                Model.invented, text = 1, "Growing up meant a farm in Norway."  # wording the plain pattern check doesn't know
                text += " That still shapes me."
            answer = {"text": text, "fact_ids": ids}
        elif "question" in ask and "your_facts" in ask:  # a member asks their own twin
            answer = {"text": ask["your_facts"][0]["content"], "fact_ids": [ask["your_facts"][0]["id"]]}
        elif "line_to_check" in ask:
            known = {f["content"]: f["id"] for f in ask["approved_facts"]}
            line = ask["line_to_check"]
            answer = {"claims": [{"words": line, "about": "self", "source": known.get(line, "none")}] if line not in REACTIONS else []}
        elif "statements" in ask:
            answer = {"supported": [s["number"] for s in ask["statements"]]}
        elif "person_a" in ask:
            side = {"learned_about_partner": [], "noticed_about_you": [], "growth": ""}
            answer = {"dimensions": [], "shared": ["Slow weekends"], "explore": ["Where they'd like to live"], "differ": ["One of you plans the weekend, the other lets it happen."], "for_a": side, "for_b": side}
        else:
            answer = {"flagged": False, "categories": []}
        data = json.dumps({
            "choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 400, "completion_tokens": 40, "total_tokens": 440},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Person:
    """A signed-in browser. The API runs behind a TLS proxy in production, so its Secure cookies are carried by hand."""

    def __init__(self, base):
        self.http = httpx.Client(base_url=base, timeout=60, headers={"Origin": ORIGIN, "X-Forwarded-Proto": "https"})
        self.cookies = {}

    def call(self, method, path, expect=200, **kwargs):
        r = self.http.request(method, path, headers={"Cookie": "; ".join(f"{k}={v}" for k, v in self.cookies.items())}, **kwargs)
        for line in r.headers.get_list("set-cookie"):
            assert "Secure" in line and "HttpOnly" in line, line.split("=", 1)[0]
            name, value = line.split(";", 1)[0].split("=", 1)
            self.cookies[name] = value
        self.http.cookies.clear()
        assert r.status_code == expect, (method, path, r.status_code, r.text[:300])
        return r.json() if "json" in r.headers.get("content-type", "") else r.text

    def sign_in(self, email, password, expect=200):
        out = self.call("POST", "/api/auth/login", expect, json={"email": email, "password": password})
        if expect == 200:
            self.http.headers["X-CSRF-Token"] = out["csrf"]
            self.id = out["user"]["id"]
        return out


def link(message, kind):
    found = re.search(rf"{re.escape(ORIGIN)}/#{kind}=(\S+)", message.get_content())
    assert found, message.get_content()
    from urllib.parse import unquote

    return unquote(found[1])


def code(secret):
    key = base64.b32decode(secret)
    d = hmac.digest(key, (int(time.time()) // 30).to_bytes(8, "big"), hashlib.sha1)
    at = d[-1] & 15
    return f"{(int.from_bytes(d[at:at + 4], 'big') & 0x7FFFFFFF) % 1000000:06d}"


@contextmanager
def stage(handler=None, crashes=False, **extra):
    """The API, the worker, a mail server and a stand-in model, running as they do in production.
    Gives (address, inbox, run a command, the environment)."""
    with tempfile.TemporaryDirectory() as tmp:
        cert, key = certificate(Path(tmp))
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        inbox = Inbox()

        def login(server, session, envelope, mechanism, data):
            return AuthResult(success=isinstance(data, LoginPassword) and (data.login, data.password) == (b"drill", b"drill-pass"))

        class Mail(Controller):
            def factory(self):
                return SMTP(self.handler, tls_context=tls, require_starttls=True, authenticator=login, auth_required=True)

        mail = Mail(inbox, hostname="127.0.0.1", port=free_port())
        mail.start()
        model = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler or Model)
        threading.Thread(target=model.serve_forever, daemon=True).start()
        port = free_port()
        env = {
            "PATH": os.environ["PATH"], "SOULPLEX_SKIP_DOTENV": "1", "APP_ENV": "production", "DATABASE_URL": DB,
            "APP_ORIGIN": ORIGIN, "INVITE_ONLY": "1", "ALLOW_PHOTO_UPLOADS": "0",
            "AI_PROVIDER": "0g", "AI_BASE_URL": f"http://127.0.0.1:{model.server_port}/v1", "AI_API_KEY": "sk-drill",
            "AI_MODEL": "drill-model", "AI_DAILY_TOKEN_LIMIT": "250000", "MINDS_DAILY_DATE_LIMIT": "10",
            "SMTP_HOST": "localhost", "SMTP_PORT": str(mail.port), "SMTP_FROM": "Soulplex <hello@drill.soulplex.test>",
            "SMTP_USERNAME": "drill", "SMTP_PASSWORD": "drill-pass", "SSL_CERT_FILE": cert,
            "MINDS_TOKEN_KEYS": base64.urlsafe_b64encode(os.urandom(32)).decode(),
            "STATIC_DIR": str(ROOT / "frontend/dist"), "MOBILE_STATIC_DIR": str(ROOT / "mobile-web"), **extra,
        }
        env = {k: v.replace("{port}", str(port)) for k, v in env.items()}
        run = lambda *args: subprocess.run([sys.executable, *args], cwd=ROOT / "backend", env=env, capture_output=True, text=True)
        wipe = run("-c", "from app.db import Base, engine; Base.metadata.drop_all(engine)")
        assert not wipe.returncode, wipe.stderr[-800:]
        logs = {name: open(Path(tmp) / f"{name}.log", "w+") for name in ("api", "worker")}
        processes = [subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
            cwd=ROOT / "backend", env=env, stdout=logs["api"], stderr=subprocess.STDOUT)]
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if httpx.get(base + "/api/health", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.3)
            else:
                raise AssertionError("The API did not start")
            processes.append(subprocess.Popen([sys.executable, "-m", "app.worker"], cwd=ROOT / "backend", env=env,
                                              stdout=logs["worker"], stderr=subprocess.STDOUT))
            yield base, inbox, run, env
        except BaseException:
            for name, f in logs.items():
                f.seek(0)
                print(f"--- {name} log\n" + f.read()[-3000:])
            raise
        finally:
            for p in processes:
                p.terminate()
            for p in processes:
                p.wait(20)
            mail.stop()
            model.shutdown()
        for name, f in logs.items():
            f.seek(0)
            text = f.read()
            assert crashes or "Traceback" not in text, (name, text[-3000:])
            assert not re.search(r"drill-pass|sk-drill|@example\.com", text), f"{name} log holds a secret or an address"
        ok(("no" if crashes else "no errors,") + " passwords, keys or member addresses in either log")


def main():
    with stage() as (base, inbox, run, _):
        journey(base, inbox, run)
    print("DRILL PASSED")


def journey(base, inbox, run):
    health = httpx.get(base + "/api/health").json()
    home = httpx.get(base + "/")
    assert home.status_code == 200 and "max-age" in home.headers["strict-transport-security"]
    away = httpx.get(base + "/app/dates")
    assert away.status_code == 302 and httpx.get(base + "/api/docs").status_code in (200, 404)
    ok(f"API {health['version']} in production mode, site served, older /app goes to it")

    invites = re.findall(r"[#?&]invite=([\w-]+)", run("-m", "app.cli", "invite", "--count", "3", "--links").stdout)
    assert len(invites) == 3
    profile = {"city": "Dubai", "age_min": 25, "age_max": 45, "intent": "relationship", "consent": True}
    people = {}
    for name, gender, seeking, invite in (("Nadia", "woman", ["man"], invites[0]), ("Omar", "man", ["woman"], invites[1]), ("Operator", "woman", ["man"], invites[2])):
        p = people[name] = Person(base)
        p.email, p.password = f"{name.lower()}@example.com", f"first password for {name}"
        body = {**profile, "name": name, "age": 32, "gender": gender, "seeking": seeking, "email": p.email, "password": p.password}
        p.profile = body
        if name == "Nadia":
            p.call("POST", "/api/auth/register", 403, json=body)
        p.call("POST", "/api/auth/register", json={**body, "invite": invite})
        if name == "Omar":
            again = {**body, "email": "someone-else@example.com", "invite": invites[0]}
            Person(base).call("POST", "/api/auth/register", 403, json=again)
        token = link(inbox.wait(p.email, "Verify"), "verify")
        p.call("POST", "/api/auth/verify-email", json={"token": token})
        p.call("POST", "/api/auth/verify-email", json={"token": token})  # opened twice: still yes, and nobody is signed in
        Person(base).call("POST", "/api/auth/verify-email", 400, json={"token": token[:-1] + ("A" if token[-1] != "A" else "B")})
        assert p.sign_in(p.email, p.password)["user"]["email_verified"]
    ok("invite-only sign-up, one use per code, verification emails over STARTTLS, one use per link")

    nadia, omar, operator = people.values()
    old = Person(base)
    old.sign_in(nadia.email, nadia.password)
    unknown = Person(base).call("POST", "/api/auth/request-reset", json={"email": "nobody@example.com"})
    known = Person(base).call("POST", "/api/auth/request-reset", json={"email": nadia.email})
    assert unknown == known  # the answer doesn't say who is a member
    token = link(inbox.wait(nadia.email, "Reset"), "reset")
    Person(base).call("POST", "/api/auth/reset-password", json={"token": token, "password": "a brand new password"})
    Person(base).call("POST", "/api/auth/reset-password", 400, json={"token": token, "password": "another new password"})
    old.call("GET", "/api/me", 401)
    Person(base).sign_in(nadia.email, nadia.password, 401)
    nadia.sign_in(nadia.email, "a brand new password")
    ok("account recovery: link works once, old password and every old session stop working")

    assert not run("-m", "app.cli", "promote", "--email", operator.email).returncode
    setup = run("-m", "app.mfa", "setup", operator.email)
    secret = re.search(r"secret=([A-Z2-7]+)", setup.stdout)
    assert secret, setup.stderr[-500:]
    operator.sign_in(operator.email, operator.password)
    operator.call("GET", "/api/admin", 403)
    operator.call("POST", "/api/admin/mfa/verify", json={"code": code(secret[1])})
    operator.call("GET", "/api/admin")
    ok("operator pages open only after the two-step code")

    facts = {
        "Nadia": ["I love a slow Saturday with coffee and a book.", "I take a moment before I answer in a disagreement.", "I'm happiest near the sea."],
        "Omar": ["I cook for friends most Saturdays.", "I like to talk things through the same evening.", "I'd love to live near the sea one day."],
    }
    for name, p in (("Nadia", nadia), ("Omar", omar)):
        p.call("POST", "/api/onboarding/age", json={"age": 32, "adult": True})
        p.call("PUT", "/api/privacy/permissions", json={"grants": {"allow_matching": True, "allow_virtual_interactions": True, "allow_shareable_facts": True}})
        for content in facts[name]:
            p.call("POST", "/api/memories", json={"category": "lifestyle", "content": content, "visibility": "shareable"})
        p.call("POST", "/api/memories", 422, json={"category": "lifestyle", "content": "I'm a nurse at Cleveland Clinic.", "visibility": "shareable"})
        p.call("PUT", "/api/face", json={"kind": "illustrated", "spec": {"skin": 1, "hair": 2}})
        p.call("PUT", "/api/settings", json={"email_updates": True, "auto_accept": False})
        p.call("PUT", "/api/profile", json={**{k: v for k, v in p.profile.items() if k not in ("consent", "email", "password")}, "discovery": True})
        assert p.call("POST", "/api/twin/authorize")["missing"] == ["pilot"]
        operator.call("PATCH", f"/api/admin/users/{p.id}", json={"verified": True, "disabled": False})
        inbox.wait(p.email, "approved")
        assert not p.call("POST", "/api/twin/authorize")["missing"]
    ok("two adults set up their twins, identifying text refused, operator approval emailed")

    found = nadia.call("GET", "/api/candidates")
    found = found["candidates"] if isinstance(found, dict) else found
    assert len(found) == 1 and "Omar" not in json.dumps(found)
    sid = nadia.call("POST", "/api/scenes", json={"partner_id": found[0]["id"], "venue": "auto"})["id"]
    inbox.wait(omar.email, "invitation")
    omar.call("POST", f"/api/scenes/{sid}/respond", json={"accept": True})
    began = time.monotonic()
    while (scene := nadia.call("GET", "/api/scenes/" + sid))["status"] != "completed":
        assert scene["status"] in ("queued", "running") and time.monotonic() - began < 90, (scene["status"], scene["error"])
        time.sleep(0.5)
    text = json.dumps(scene)
    assert len(scene["output"]["dialogue"]) == 8 and "Omar" not in text and "Norway" not in text and Model.invented
    ok("the worker ran the date; an invented childhood was refused and never shown")

    back = inbox.wait(nadia.email, "Your twin is back")
    inbox.wait(omar.email, "Your twin is back")
    assert back["List-Unsubscribe-Post"] and "Omar" not in back.get_content() and f"/#/dates/{sid}" in back.get_content()
    for p in (nadia, omar):
        p.call("PUT", f"/api/scenes/{sid}/participation", json={"decision": "accept", "contribution": "", "reviewed": True})
    assert nadia.call("GET", "/api/scenes/" + sid)["partner"]["name"] == "Omar"
    for p in (nadia, omar):
        p.call("POST", f"/api/scenes/{sid}/chat", json={"start": True})
    nadia.call("POST", f"/api/scenes/{sid}/messages", json={"text": "Your twin cooks. Do you?"})
    ok("both shared, both opened the chat, a message was sent")

    stop = re.search(re.escape(ORIGIN) + r"(/api/emails/off\S+)", inbox.wait(omar.email, "new message").get_content())[1]
    anyone = httpx.Client(base_url=base)
    assert "<form" in anyone.get(stop).text and anyone.post(stop, data={"List-Unsubscribe": "One-Click"}).status_code == 200
    assert not omar.call("GET", "/api/me")["user"]["studio"]["email_updates"]
    assert nadia.call("GET", "/api/me")["user"]["studio"]["email_updates"]
    ok("one-click unsubscribe without signing in, for that person only")

    usage = operator.call("GET", "/api/admin/ai-usage?days=1")
    assert "claim_check" in json.dumps(usage)
    ok("operator sees what the date cost, by step")


if __name__ == "__main__":
    main()
