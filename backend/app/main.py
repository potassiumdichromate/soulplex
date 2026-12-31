import asyncio, os, time, re, json, hashlib, secrets, logging
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Request, Response, Depends, BackgroundTasks
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import case, select, delete, or_, and_, func, update
from sqlalchemy.exc import IntegrityError, TimeoutError as PoolTimeout, OperationalError
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm import Session
from starlette.requests import ClientDisconnect
from .offloop import close_minds_loop, off_main_loop, with_password, on_minds_loop
from .db import *
from .version import VERSION
from .security import *
from .domain import *
from .ai import plain, private_detail, DETAIL_WARNING
from .ai import describe, interview, moderate, contains_contact, QUESTIONS, VENUES, ProviderError
from .about import plain_name
from . import alerts, early_access, errors, handles, legal, twin_talk, updates
from .studio import sharing_off, matching_allowed, may_auto_join, may_start_virtual, pilot_metrics, report_counts, suspicious
from .minds import (
    enabled as minds_enabled,
    bind_mind,
    private_reply,
)
from . import minds as minds_client
from .minds_connect import may_host, usable_mind
from .mind_sync import enqueue as enqueue_mind, pair_payload
from .studio import cities_fit, external_allowed, reach
from .places import valid_city
from . import readahead
from .auth_flow import digest, mail_ready, issue_token, consume_token, send_auth_email, send_approval_email
from .auth_flow import check_invite, invite_only, redeem_invite
from .usage import KEEP_DAYS, log as usage_log, area as usage_area, route as usage_route, summary as usage_summary
from .usage import flush as flush_usage, flush_forever as flush_usage_forever


@asynccontextmanager
async def lifespan(app):
    if PRODUCTION and not all(o.startswith("https://") for o in ORIGINS):
        raise RuntimeError("Production requires HTTPS for every APP_ORIGIN.")
    if PRODUCTION and not os.getenv("AI_API_KEY"):
        raise RuntimeError("AI_API_KEY is required for safety screening.")
    if PRODUCTION and not os.getenv("AI_MODEL") and not minds_client.builder_enabled():
        raise RuntimeError(
            "Set AI_MODEL, or MINDS_BUILDER_API_KEY so Minds write the dates."
        )
    if PRODUCTION and minds_enabled() and not os.getenv(
        "MINDS_API_BASE", "https://api.build.hellominds.ai"
    ).startswith("https://"):
        raise RuntimeError("MINDS_API_BASE must use https in production.")
    if PRODUCTION and not mail_ready():
        raise RuntimeError(
            "Production requires SMTP_HOST and SMTP_FROM for email verification and recovery."
        )
    if not PRODUCTION and (
        not os.getenv("AI_API_KEY") or (not os.getenv("AI_MODEL") and not minds_client.builder_enabled())
    ):
        logging.warning(
            "Local start without AI_API_KEY and AI_MODEL or MINDS_BUILDER_API_KEY. "
            "The site will load. Dates and safety screening wait until those are set."
        )
    from .usage import require_limit

    require_limit()
    init_db()
    from .profile_upgrade import protect_legacy_facts
    with SessionLocal.begin() as session:
        protect_legacy_facts(session)
    handles.load()
    usage_log.info("%s service=web minds=%s", describe(), "on" if minds_enabled() else "off")
    flusher = asyncio.create_task(flush_usage_forever())
    watcher = asyncio.create_task(alerts.watch_worker())
    yield
    flusher.cancel()
    watcher.cancel()
    flush_usage()
    await minds_client.aclose()
    await close_minds_loop(minds_client.aclose)


app = FastAPI(
    title="Soulplex pilot API",
    version=VERSION,
    lifespan=lifespan,
    docs_url="/api/docs" if not PRODUCTION else None,
    redoc_url="/redoc" if not PRODUCTION else None,
    openapi_url="/api/openapi.json" if not PRODUCTION else None,
)
# compress text responses (JS, CSS, HTML, JSON): roughly 3x less to download on slow networks
app.add_middleware(GZipMiddleware, minimum_size=800, compresslevel=6)


# Bodies above the usual size, held in memory while they are read.
BIG_BODIES = asyncio.Semaphore(3)


def _signed_in(request):
    with SessionLocal() as db:
        try:
            authenticate(request, db)
            return True
        except HTTPException:
            return False


def unstorable(body):
    """JSON text with a null character or half an emoji. The quick look first: almost no request needs the second."""
    if b"\x00" in body:  # never valid in JSON as UTF-8, and it would be how to hide one in UTF-16
        return True
    if not re.search(rb"\\u(?:0000|[dD][89a-fA-F])", body):
        return False

    def bad(value):
        if isinstance(value, str):
            return "\x00" in value or any("\ud800" <= c <= "\udfff" for c in value)
        if isinstance(value, dict):
            return any(bad(k) or bad(v) for k, v in value.items())
        return isinstance(value, list) and any(map(bad, value))

    try:
        return bad(json.loads(body))
    except (ValueError, RecursionError):
        return True


BODY_CAPS = {"/api/transcribe": 8 * 1024 * 1024, "/api/face": 300_000, "/api/about": 16_000, "/api/page-error": 4096}


async def answer(request, call_next):
    """The answer from the rest of the app. Someone who left before it was ready is not a fault of ours."""
    try:
        return await call_next(request)
    except RuntimeError as exc:  # a file being sent stops when nobody is there, and the framework calls that an error
        if str(exc) == "No response returned." and await request.is_disconnected():
            return Response(status_code=400)
        raise


@app.middleware("http")
async def security_headers(request, call_next):
    usage_area.set(usage_route(request.method, request.url.path))
    # PostgreSQL can't store these, so they would end as a server error deep inside. No real request has them.
    if b"%00" in request.scope.get("raw_path", b"") + request.url.query.encode() or "\0" in request.url.path:
        return JSONResponse({"detail": "That request can't be read."}, status_code=400)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in ORIGINS:
            return JSONResponse({"detail": "Origin not allowed."}, status_code=403)
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > (
            BODY_CAPS.get(request.url.path, 32768)
        ):
            return JSONResponse({"detail": "Request is too large."}, status_code=413)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        cap = BODY_CAPS.get(request.url.path, 32768)
        # Only a member may make the server hold a large body, and only a few at a time.
        if cap > 32768:
            try:
                if not await asyncio.to_thread(_signed_in, request):
                    cap = 32768
            except (PoolTimeout, OperationalError) as exc:
                return await database_busy(request, exc)
        if int(request.headers.get("content-length", "0")) > cap:
            return JSONResponse({"detail": "Request is too large."}, status_code=413)
        gate = BIG_BODIES if cap > 1_000_000 else None
        if gate and gate.locked():
            return JSONResponse({"detail": "Busy right now. Please try again."}, status_code=503)
        if gate:
            await gate.acquire()
        try:
            chunks = []
            size = 0
            try:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > cap:
                        return JSONResponse({"detail": "Request is too large."}, status_code=413)
                    chunks.append(chunk)
            except ClientDisconnect:  # their connection dropped halfway: nobody is left to answer, and nothing is broken
                return Response(status_code=400)
            request._body = b"".join(chunks)
            if request.url.path != "/api/transcribe" and unstorable(request._body):
                return JSONResponse({"detail": "That text has characters we can't save."}, status_code=400)
            response = await answer(request, call_next)
        finally:
            if gate:
                gate.release()
    else:
        response = await answer(request, call_next)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(self), geolocation=()"
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob:; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif request.url.path.startswith("/models/") and request.url.path.endswith(".glb"):
        response.headers["Cache-Control"] = "public, max-age=604800"
    elif request.url.path.startswith("/assets/"):
        # file names contain a content hash, so browsers can keep them for a year
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-cache"
    if PRODUCTION:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


@app.exception_handler(PoolTimeout)
@app.exception_handler(OperationalError)
async def database_busy(request, exc):
    logging.warning("Database request unavailable (%s)", type(exc).__name__)
    return JSONResponse({"detail": "Soulplex is busy or reconnecting. Please try again in a moment."},
                        status_code=503, headers={"Retry-After": "5"})


@app.exception_handler(AccountGone)
async def account_gone(request, exc):
    return JSONResponse({"detail": "Account unavailable."}, status_code=401)


@app.exception_handler(StaleDataError)
async def changed_elsewhere(request, exc):
    return JSONResponse({"detail": "This was changed or deleted somewhere else. Refresh and try again."}, status_code=409)


@app.exception_handler(Exception)
async def unexpected(request, exc):
    # The address as it is written in the code, "/api/scenes/{sid}", so no id or name comes along.
    errors.server(exc, f"{request.method} {getattr(request.scope.get('route'), 'path', 'a page')}")
    return JSONResponse({"detail": "Soulplex is having trouble right now. Please try again in a moment."}, status_code=500)


@app.exception_handler(ProviderError)
async def ai_error(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Strict):
    name: str = Field(min_length=1, max_length=40)
    age: int = Field(ge=18, le=100)
    city: str = Field(max_length=60)  # checked against places.CITIES in validate_profile
    gender: Literal["woman", "man", "nonbinary", "self-described", "prefer_not"]
    seeking: list[Literal["woman", "man", "nonbinary", "self-described", "prefer_not"]] = Field(
        min_length=1, max_length=5
    )
    age_min: int = Field(ge=18, le=100)
    age_max: int = Field(ge=18, le=100)
    intent: Literal["relationship", "marriage", "dating"]
    contact: str = Field(default="", max_length=160)
    discovery: bool = False


class Register(Profile):
    # age and who they'd like to meet are asked in onboarding straight after sign-up;
    # these placeholders hold until then (discovery stays off until onboarding finishes)
    age: int = Field(default=18, ge=18, le=100)
    seeking: list[Literal["woman", "man", "nonbinary", "self-described"]] = Field(
        default_factory=lambda: ["woman", "man", "nonbinary", "self-described"], min_length=1, max_length=4
    )
    email: str = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)
    consent: bool
    invite: str = Field(default="", max_length=200)


class Login(Strict):
    email: str
    password: str = Field(max_length=128)


class EmailAddress(Strict):
    email: str = Field(max_length=254)


class AuthLink(Strict):
    token: str = Field(min_length=20, max_length=200)


class ResetPassword(AuthLink):
    password: str = Field(min_length=12, max_length=128)


class Chat(Strict):
    message: str = Field(min_length=2, max_length=2000)


class DirectText(Strict):
    text: str = Field(min_length=1, max_length=2000)


class MemoryEdit(Strict):
    content: str = Field(min_length=1, max_length=600)
    visibility: Literal["private", "twin", "shareable"]
    status: Literal["approved", "rejected"]
    expected_version: int


class NewTrait(Strict):
    category: Literal[
        "backstory", "values", "lifestyle", "communication", "future", "interests", "boundaries"
    ]
    content: str = Field(min_length=3, max_length=600)
    visibility: Literal["private", "twin", "shareable"] = "private"
    # set when the fact answers one of the tap-to-answer questions: answering again replaces it
    question_id: str | None = Field(default=None, pattern=r"^[a-z0-9_]{2,40}$")


class FaceInput(Strict):
    kind: Literal["illustrated", "photo", "none"]
    spec: dict | None = None
    photo: str | None = None
    public: str | None = None
    style: Literal["natural", "dreamy", "painted"] = "natural"
    reveal: Literal["everyone", "mutual"] = "mutual"


class Explore(Strict):
    count: int = Field(default=3, ge=1, le=3)


class StartScene(Strict):
    partner_id: str
    venue: str = Field(default="auto", max_length=20)  # a date type id, or "auto" to let the agents pick
    waive: bool = False


class Respond(Strict):
    accept: bool


class SettingsInput(Strict):
    auto_accept: bool | None = None
    public_dates: bool | None = None
    email_updates: bool | None = None
    contact: str | None = Field(default=None, max_length=160)


class Participate(Strict):
    reviewed: bool
    contribution: str = Field(default="", max_length=800)
    decision: Literal["pending", "accept", "pass"] = "pending"
    next_step: Literal["video", "public_cafe"] = "video"


class Feedback(Strict):
    met: bool
    represented_accurately: bool
    wants_second_date: bool | None = None


class ReportInput(Strict):
    target_id: str
    reason: str = Field(min_length=5, max_length=1000)


class AdminEdit(Strict):
    verified: bool
    disabled: bool
    identity_status: Literal["unverified", "pending", "verified"] | None = None


class DeleteAccount(Strict):
    confirmation: Literal["DELETE"]
    password: str


def me(request, db, mutate=False):
    return authenticate(request, db, mutate)[0]


def validate_profile(p):
    if not valid_city(p.city):
        raise HTTPException(422, "Choose your country and a city from the list.")
    if p.age_min > p.age_max:
        raise HTTPException(422, "Minimum age must not exceed maximum age.")
    if contains_contact(p.name) or plain_name(p.name) != p.name or not any(c.isalpha() for c in p.name):
        raise HTTPException(
            422, "Use a first name or nickname: letters and spaces, without contact details or symbols."
        )


def auth_limit(request, db, email=""):
    """Sign-in attempts. The tight limit is per visitor and address together, so a stranger guessing at someone's
    account uses up their own tries, not that person's."""
    ip = hashlib.sha256(client_ip(request).encode()).hexdigest()
    # Commit after each counter. Failed logins must still consume their quota, and a rejection must not leave an
    # earlier counter's write lock behind: the next request would wait for it on the event loop thread.
    try:
        quota(db, "auth:" + ip, 200)
        db.commit()
        if email:
            who = hashlib.sha256(email.lower().encode()).hexdigest()
            quota(db, f"auth-pair:{ip}:{who}", 15)
            db.commit()
            quota(db, "auth-email:" + who, 200)
            db.commit()
    except HTTPException:
        db.rollback()  # a refused attempt holds nothing; counters already committed stay counted
        raise HTTPException(429, "Too many attempts today. Please try again tomorrow, or contact the Soulplex team.")


def invite_request_url():
    """Where someone without a code can ask for one: a form or mailbox the team owns. Empty hides the link."""
    url = os.getenv("INVITE_REQUEST_URL", "").strip()
    return url if url.startswith(("https://", "mailto:")) else ""


@app.get("/api/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {
        "ok": True,
        "version": VERSION,
        "mode": "live",
        "invite_only": invite_only(),
        "invite_request": invite_request_url(),
        "notice": legal.ready(),
        "minds": minds_enabled(),
        "minds_circuit": minds_client.snapshot()["circuit"]["state"] if minds_enabled() else None,
        "venues": VENUES,
        "worker": alerts.worker_status(db)["state"],
    }


@app.get("/api/health/worker")
def worker_health(db: Session = Depends(get_db)):
    """For an uptime monitor: 200 while the worker beats, 503 when it is late or has never run."""
    status = alerts.worker_status(db)
    status.pop("alerts", None)  # how the team is set up is for the operator page
    return JSONResponse(status, status_code=200 if status["state"] == "ok" else 503)


@app.post("/api/auth/register")
@with_password
async def register(
    body: Register, request: Request, response: Response, db: Session = Depends(get_db)
):
    auth_limit(request, db, body.email)
    validate_profile(body)
    if not body.consent:
        raise HTTPException(422, "Consent to service processing is required.")
    email = body.email.lower()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise HTTPException(422, "Enter a valid email.")
    if not mail_ready():
        raise HTTPException(503, "Email delivery is unavailable. Try again later.")
    invite = body.invite.strip()
    check_invite(db, invite)
    db.commit()  # no connection is held while the password is hashed
    hashed = await asyncio.to_thread(hash_password, body.password)
    data = body.model_dump(exclude={"email", "password", "consent", "invite"})
    data["discovery"] = False
    u = User(
        **data,
        email=email,
        password=hashed,
        email_verified=False,
        synthetic=False,
        auto_accept=False,
    )
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "This account cannot be registered. Try signing in.")
    early_access.forget(db, email)
    redeem_invite(db, invite, u)  # any failure from here to the commit gives the code back
    from .faces import apply_auto_face

    apply_auto_face(u)
    # A Mind is created later, only after this person allows Hello Minds.
    raw = issue_token(db, u, "verify")
    csrf = new_session(db, u, response)
    log(db, u, "service_consent_v1", legal.VERSION)  # which notice and terms they were shown
    db.commit()
    address, answer = u.email, {"user": own_profile(u), "csrf": csrf, "mode": "live"}
    db.commit()
    # Off the event loop, and after the account is safe: a slow mail server must not stall everyone, and a failed one
    # must not show an error for an account that now exists. The member can ask for the link again.
    try:
        await asyncio.to_thread(send_auth_email, address, raw, "verify")
        answer["mail_sent"] = True
    except HTTPException:
        answer["mail_sent"] = False
    return answer


@app.post("/api/auth/login")
@with_password
async def login(
    body: Login, request: Request, response: Response, db: Session = Depends(get_db)
):
    auth_limit(request, db, body.email)
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    encoded = u.password if u else DUMMY_HASH
    # Give the connection back before waiting: a burst of sign-ins parked here with connections checked out would
    # empty the pool and freeze the event loop on the next query.
    db.commit()
    # Off the event loop: hashing takes long enough to stall every other request.
    if not await asyncio.to_thread(check_password, body.password, encoded) or not u or u.disabled:
        raise HTTPException(401, "Email or password is incorrect.")
    if not u.password.startswith("scrypt$65536$"):
        u.password = await asyncio.to_thread(hash_password, body.password)
    if minds_enabled() and not u.mind_id and external_allowed(db, u) and may_host(db, u.id):
        enqueue_mind(db, u.id, "awaken")  # the worker does it, so signing in never waits for Hello Minds
    csrf = new_session(db, u, response)
    db.commit()
    return {"user": own_profile(u), "csrf": csrf, "mode": "live"}


@app.post("/api/auth/resend-verification")
def resend_verification(request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    auth_limit(request, db, u.email)
    if not u.email_verified:
        raw = issue_token(db, u, "verify")
        db.commit()
        send_auth_email(u.email, raw, "verify")
    return {"ok": True}


@app.post("/api/auth/verify-email")
def verify_email(body: AuthLink, request: Request, db: Session = Depends(get_db)):
    auth_limit(request, db)
    # Opening the same link again, from another device or because the first page was closed, isn't a failure. It says
    # yes and does nothing: the link signs nobody in.
    used = db.get(AuthToken, digest(body.token)) if len(body.token) <= 200 else None
    if used and used.purpose == "verified" and used.expires > time.time():
        return {"ok": True}
    u = consume_token(db, body.token, "verify")
    db.add(AuthToken(token=digest(body.token), user_id=u.id, purpose="verified", expires=time.time() + 86400))
    u.email_verified = True
    auto_discovery(u)
    log(db, u, "email_verified")
    db.commit()
    return {"ok": True}


@app.post("/api/auth/request-reset")
def request_reset(body: EmailAddress, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    auth_limit(request, db, body.email)
    u = db.scalar(
        select(User).where(User.email == body.email.lower(), User.disabled == False)
    )
    if u:
        raw = issue_token(db, u, "reset")
        db.commit()
        # After the answer is sent: how long it takes must not show whether this email is registered.
        background.add_task(_send_reset, u.email, raw)
    return {
        "ok": True,
        "message": "If that account exists, a reset link has been sent.",
    }


def _send_reset(address, raw):
    try:
        send_auth_email(address, raw, "reset")
    except HTTPException:
        logging.warning("Password-reset email could not be delivered.")


@app.post("/api/auth/reset-password")
def reset_password(
    body: ResetPassword, request: Request, db: Session = Depends(get_db)
):
    auth_limit(request, db)
    u = consume_token(db, body.token, "reset")
    u.password = hash_password(body.password)
    db.execute(delete(AuthSession).where(AuthSession.user_id == u.id))
    db.execute(delete(AuthToken).where(AuthToken.user_id == u.id))
    log(db, u, "password_reset")
    db.commit()
    return {"ok": True}


def _queue_sync(user):
    """Approved facts changed. The outbox re-sends the whole persona, so withdrawals reach the Mind too.

    The send waits MINDS_SYNC_DELAY seconds after the last change, so a step-by-step form sends one
    persona at the end instead of one per step. Dates and chat read facts from the database, not
    from the persona, so the wait never makes them use stale facts.
    """
    if not user or not user.mind_id:
        return
    with SessionLocal() as db:
        enqueue_mind(db, user.id, "sync_persona", delay=float(os.getenv("MINDS_SYNC_DELAY", "60")))
        db.commit()


@app.get("/api/me")
def get_me(request: Request, db: Session = Depends(get_db)):
    from .faces import apply_auto_face

    u, s = authenticate(request, db)
    if apply_auto_face(u):
        db.commit()
    return {"user": own_profile(u), "csrf": s.csrf, "mode": "live"}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    from . import mfa

    u, s = authenticate(request, db, True)
    mfa.forget_session(db, s.token)
    db.delete(s)
    db.commit()
    response.delete_cookie("soulplex_session")
    return {"ok": True}


@app.put("/api/profile")
def profile(
    body: Profile,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    u = me(request, db, True)
    validate_profile(body)
    # Discovery needs a verified email, the same rule date_ready() and discovery_blocker() use.
    # Only check when switching it on: a save that keeps discovery as it is must always work.
    if body.discovery and not u.discovery and not u.email_verified:
        raise HTTPException(409, "Verify your email before turning on discovery.")
    values = body.model_dump()
    # The twin never sees these two, so saving them must not start a new memory version.
    changed = any(getattr(u, key) != value for key, value in values.items() if key not in ("contact", "discovery"))
    for key, value in values.items():
        setattr(u, key, value)
    from .faces import apply_auto_face

    apply_auto_face(u)
    if not changed:
        # The profile editor saves on every step. An unchanged save must not start a new
        # memory version, which would send the agent back to people it already met.
        log(db, u, "profile_and_discovery_updated")
        db.commit()
        return own_profile(u)
    db.execute(
        update(User)
        .where(User.id == u.id)
        .values(memory_version=User.memory_version + 1)
    )
    db.refresh(u)
    log(db, u, "profile_and_discovery_updated")
    db.commit()
    _queue_sync(u)
    return own_profile(u)


@app.put("/api/about")
@off_main_loop
async def set_about(
    request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    """Save the About-me profile and regenerate the agent traits it implies."""
    from .about import clean, facts

    u = me(request, db, True)
    quota(db, "about:" + u.id, 60)
    try:
        body = await request.json()
        about = clean(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if about == (u.about or {}):
        # The profile editor saves on every step, often with nothing new here.
        return own_profile(u)

    def texts_of(data):
        return [p["answer"] for p in data.get("prompts", [])] + [data.get("job", ""), data.get("hometown", "")]

    texts = texts_of(about)
    if any(contains_contact(t) for t in texts):
        raise HTTPException(422, "Keep contact details out of your profile. If you both start a private chat, you can talk there.")
    # Saved text already passed screening. Each check is a model call on providers without a
    # moderation endpoint, so screen only what is new.
    screened = set(texts_of(u.about or {}))
    db.commit()  # keeps the quota counted, and holds no connection while the checks run
    for t in dict.fromkeys(x for x in texts if x and x not in screened):
        await moderate(t)
    db.rollback()
    u = me(request, db, True)
    about_rows = (Memory.user_id == u.id, Memory.source_id.like("about:%"))
    # A fact the owner made private stays private when the profile is saved again.
    kept = {(m.source_id, m.content): m.visibility for m in db.scalars(
        select(Memory).where(*about_rows, Memory.status == "approved")
    )}
    db.execute(delete(Memory).where(*about_rows))
    fresh = facts(about)
    said = {("about:" + key, sentence) for key, _, sentence in fresh}
    retire_fact(db, u.id, *(content for (key, content), scope in kept.items()
                            if scope == "shareable" and (key, content) not in said))
    for key, category, sentence in fresh:
        db.add(
            Memory(
                user_id=u.id,
                category=category,
                content=sentence,
                source_quote=sentence,
                source_id="about:" + key,
                status="approved",
                visibility=kept.get(("about:" + key, sentence), "private"),
            )
        )
    # Keys the setup flow owns survive a profile edit.
    for key in ("studio_habits", "partner_active", "studio_dealbreakers", "partner_values", "distance"):
        if key in (u.about or {}):
            about[key] = u.about[key]
    u.about = about
    db.execute(update(User).where(User.id == u.id).values(memory_version=User.memory_version + 1))
    log(db, u, "about_updated")
    db.commit()
    db.refresh(u)
    _queue_sync(u)  # also when everything was cleared: the Mind has to hear about that too
    return own_profile(u)


@app.put("/api/face")
def set_face(body: FaceInput, request: Request, db: Session = Depends(get_db)):
    """Give my agent a face. Photos ship with a soft-focus public variant."""
    from .faces import clean_spec, clean_image

    u = me(request, db, True)
    if body.kind == "photo" and not photo_uploads_enabled():
        raise HTTPException(403, "Photo uploads are paused. Choose an illustration instead.")
    quota(db, "face:" + u.id, 30)
    try:
        if body.kind == "illustrated":
            face = {"kind": "illustrated", "spec": clean_spec(body.spec)}
        elif body.kind == "photo":
            if body.reveal == "mutual" and (not body.public or body.public == body.photo):
                raise ValueError("A photo kept for matches needs its soft-focus copy for everyone else.")
            face = {
                "kind": "photo",
                "photo": clean_image(body.photo),
                "public": clean_image(body.public or body.photo),
                "style": body.style,
                "reveal": body.reveal,
            }
        else:
            face = {}
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    u.face = face
    auto_discovery(u)
    log(db, u, "face_updated")
    db.commit()
    return own_profile(u)


@app.get("/api/chat")
def chat_history(request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    rows = db.scalars(
        select(Message).where(Message.user_id == u.id).order_by(Message.created)
    ).all()
    return {
        "messages": [{"id": m.id, "role": m.role, "content": m.content} for m in rows],
        "opening": (
            "I'm your twin. I'll only take something on a date after you approve it. "
            if u.mind_id
            else ""
        )
        + QUESTIONS[0][1],
        "mind": bool(u.mind_id),
    }


@app.post("/api/chat")
@on_minds_loop
async def chat(body: Chat, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    if not u.email_verified:
        raise HTTPException(403, "Verify your email before using the AI guide.")
    quota(db, "chat:" + u.id, 40)
    db.commit()
    if minds_enabled():
        await bind_mind(db, u)
    u = me(request, db, True)
    # The Mind speaks only for people who allowed the external provider.
    use_mind = bool(usable_mind(db, u))
    # Without a model, the interview keeps exact quotes and needs no inference.
    quote_only = use_mind or (minds_enabled() and not os.getenv("AI_MODEL"))
    if quote_only:
        db.commit()  # no connection is held while a model runs
        await moderate(body.message)
    history = db.scalars(
        select(Message).where(Message.user_id == u.id).order_by(Message.created)
    ).all()
    idx = sum(m.role == "user" for m in history)
    turns = [{"role": m.role, "content": m.content} for m in history]
    known = [m.content for m in memories(db, u.id)[:16]]
    db.commit()  # read what the model needs first, then let go of the connection
    result, tokens = await interview(body.message, turns, known, idx, mind=quote_only)
    if use_mind:
        from .db import PersonalityProfile
        from .personality import style_hints

        approved = [
            {"category": m.category, "content": m.content}
            for m in memories(db, u.id, True)[:16]
        ]
        from .domain import owner_style
        style = [*owner_style(db, u), *style_hints(db.get(PersonalityProfile, u.id))]
        db.commit()
        spoken = await private_reply(u, body.message, approved, style)
        if spoken:
            await moderate(spoken)
            result.reply = spoken
        else:
            result.reply += " Your twin is still thinking. Ask again in a moment."
    db.rollback()
    u = me(request, db, True)
    source = Message(user_id=u.id, role="user", content=body.message)
    db.add(source)
    db.flush()
    db.add(Message(user_id=u.id, role="assistant", content=result.reply))
    for fact in result.facts:
        if same_fact(db, u.id, fact.quote):
            continue  # already known or already waiting for review
        db.add(
            Memory(
                user_id=u.id,
                category=fact.category,
                content=fact.quote,
                source_quote=fact.quote,
                source_id=source.id,
            )
        )
    log(db, u, "chat_answer")
    db.commit()
    return {"reply": result.reply, "proposals": len(result.facts), "tokens": tokens}


@app.get("/api/memories")
def list_memories(request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    confirmed = (u.studio or {}).get("confirmed") or {}
    # "held": marked for dates, but it could identify them, so no twin ever sees it until it is reworded.
    return [
        fact_data(m) | {"confirmed": confirmed.get(m.id) == m.version, "held": m.visibility == "shareable" and private_detail(m.content, u)}
        for m in db.scalars(
            select(Memory).where(Memory.user_id == u.id).order_by(Memory.updated.desc())
        )
    ]


@app.patch("/api/memories/{mid}")
@off_main_loop
async def edit_memory(
    mid: str,
    body: MemoryEdit,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    u = me(request, db, True)
    m = db.get(Memory, mid)
    if not m or m.user_id != u.id:
        raise HTTPException(404)
    if m.version != body.expected_version:
        raise HTTPException(409, "This memory changed. Refresh before editing.")
    if body.visibility == "shareable" and contains_contact(body.content):
        raise HTTPException(
            422,
            "Keep contact details out of what your twin knows. If you both start a private chat, you can talk there.",
        )
    if body.visibility == "shareable" and sharing_off(db, u.id):
        raise HTTPException(409, SHARING_OFF)
    if body.visibility == "shareable" and private_detail(body.content, u):
        raise HTTPException(422, DETAIL_WARNING)
    was = m.content if m.visibility == "shareable" and m.status == "approved" else None
    quota(db, "edit:" + u.id, 120)
    db.commit()
    await moderate(body.content)
    db.rollback()
    u = me(request, db, True)
    if body.visibility == "shareable":
        if private_detail(body.content, u):
            raise HTTPException(422, DETAIL_WARNING)
        if sharing_off(db, u.id):
            raise HTTPException(409, SHARING_OFF)
    changed = db.execute(
        update(Memory)
        .where(
            Memory.id == mid,
            Memory.user_id == u.id,
            Memory.version == body.expected_version,
        )
        .values(
            content=body.content,
            status=body.status,
            visibility=body.visibility,
            version=Memory.version + 1,
            updated=time.time(),
        )
    )
    if not changed.rowcount:
        raise HTTPException(409, "This memory changed. Refresh before editing.")
    db.execute(
        update(User)
        .where(User.id == u.id)
        .values(memory_version=User.memory_version + 1)
    )
    db.expire_all()
    m = db.get(Memory, mid)
    if was and (was, "shareable", "approved") != (m.content, m.visibility, m.status):
        retire_fact(db, u.id, was)
    log(db, u, "memory_" + body.status, mid)
    db.commit()
    _queue_sync(u)
    return fact_data(m)


@app.post("/api/memories/{mid}/confirm")
def confirm_memory(mid: str, request: Request, db: Session = Depends(get_db)):
    """"That's me." Notes that the owner checked this exact wording. It changes nothing about who may use it."""
    u = me(request, db, True)
    m = db.get(Memory, mid)
    if not m or m.user_id != u.id or m.status != "approved":
        raise HTTPException(404)
    live = set(db.scalars(select(Memory.id).where(Memory.user_id == u.id)))
    old = (u.studio or {}).get("confirmed") or {}
    u.studio = {**(u.studio or {}), "confirmed": {k: v for k, v in old.items() if k in live} | {mid: m.version}}
    log(db, u, "memory_confirmed", mid)
    db.commit()
    return {"ok": True}


SHARING_OFF = "Your twin can't mention anything yet. Turn on sharing for the answers you mark, then save this again."


def _norm(text):
    import unicodedata

    plain = unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", plain).split())


def same_fact(db, user_id, content):
    """An existing, not-rejected fact that says the same thing (case and punctuation ignored)."""
    key = _norm(content)
    if not key:
        return None
    for row in db.scalars(select(Memory).where(Memory.user_id == user_id, Memory.status != "rejected")):
        if _norm(row.content) == key:
            return row
    return None


@app.post("/api/memories")
@off_main_loop
async def add_trait(
    body: NewTrait,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """The owner writes a behaviour trait directly. Owner-authored, so it is approved."""
    u = me(request, db, True)
    if body.visibility == "shareable" and sharing_off(db, u.id):
        raise HTTPException(409, SHARING_OFF)
    if body.visibility == "shareable" and private_detail(body.content, u):
        raise HTTPException(422, DETAIL_WARNING)
    quota(db, "trait:" + u.id, 60)
    db.commit()
    if contains_contact(body.content):
        raise HTTPException(
            422,
            "Keep contact details out of what your twin knows. If you both start a private chat, you can talk there.",
        )
    await moderate(body.content)
    db.rollback()
    u = me(request, db, True)
    if body.visibility == "shareable":
        if private_detail(body.content, u):
            raise HTTPException(422, DETAIL_WARNING)
        if sharing_off(db, u.id):
            raise HTTPException(409, SHARING_OFF)
    content = body.content.strip()
    source_id = "quick:" + body.question_id if body.question_id else "owner-written"
    # One fact per question, and never the same sentence twice: update instead of stacking copies.
    m = None
    if body.question_id:
        m = db.scalars(select(Memory).where(Memory.user_id == u.id, Memory.source_id == source_id)).first()
    m = m or same_fact(db, u.id, content)
    if m:
        changed = m.content != content or m.visibility != body.visibility or m.status != "approved"
        if changed and m.visibility == "shareable":
            retire_fact(db, u.id, m.content)
        m.content, m.source_quote, m.visibility, m.status = content, content, body.visibility, "approved"
        m.category = body.category
        if changed:
            m.version = (m.version or 1) + 1
    else:
        m = Memory(
            user_id=u.id,
            category=body.category,
            content=content,
            source_quote=content,
            source_id=source_id,
            status="approved",
            visibility=body.visibility,
        )
        db.add(m)
    db.execute(
        update(User)
        .where(User.id == u.id)
        .values(memory_version=User.memory_version + 1)
    )
    log(db, u, "trait_added")
    db.commit()
    _queue_sync(u)
    return fact_data(m)


@app.delete("/api/memories/{mid}")
def delete_memory(mid: str, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    m = db.get(Memory, mid)
    if not m or m.user_id != u.id:
        raise HTTPException(404)
    if m.visibility == "shareable":
        retire_fact(db, u.id, m.content)
    db.delete(m)
    db.execute(
        update(User)
        .where(User.id == u.id)
        .values(memory_version=User.memory_version + 1)
    )
    log(db, u, "memory_deleted", mid)
    db.commit()
    _queue_sync(u)
    return {"ok": True}


def eligible_partners(db, u, ahead=False):
    """`ahead` reads everyone's rows together. Only for a request that doesn't write (see readahead.py)."""
    people = db.scalars(
        select(User)
        .where(
            User.city.in_(reach(u)),
            User.discovery == True,
            User.email_verified == True,
            User.disabled == False,
            User.id != u.id,
        )
        .order_by(User.created)
        .limit(300)
    ).all()
    if ahead:
        readahead.people(db, u, [p.id for p in people])
    for p in people:
        if p.age_verified and eligible(db, u, p):
            # traits are optional: an agent without any keeps the date light and general
            yield p, memories(db, p.id, True)


def discovery_blocker(db, u):
    if not u.email_verified:
        return "Verify your email first."
    if not u.age_verified:
        return "Confirm that you're 18 or older first."
    if not has_face(u):
        return "Choose your twin’s appearance."
    if not u.discovery:
        return "Turn on discovery in Settings so other twins can meet yours."
    if not matching_allowed(db, u) or not may_start_virtual(db, u):
        return "Allow matching and virtual dates in Settings first. Every permission starts off until you turn it on."
    if not u.verified:
        # Last, so a member finishes their own steps while they wait.
        return "The Soulplex team approves each pilot member before their twin can date. We'll let you know."
    return ""


def preview_resonance(own, facts, limit=3):
    """Cheap pre-date signal from shared themes; the real score comes after the date."""
    from .resonance import _dim_themes, DIMENSIONS

    ta, tb = _dim_themes([fact_data(m) for m in own]), _dim_themes(
        [fact_data(m) for m in facts]
    )
    common = sorted({t for d in DIMENSIONS for t in (ta[d] & tb[d]) if t})
    return common[:limit]


@app.get("/api/candidates")
def candidates(request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    blocker = discovery_blocker(db, u)
    if blocker:
        return {"candidates": [], "reason": blocker, "blocked": True}
    result = []
    partners = list(eligible_partners(db, u, ahead=True))
    own = memories(db, u.id, True)
    for p, facts in partners:
        common = preview_resonance(own, facts)
        result.append(
            {
                **anonymous_profile(p, u.id),
                "preview": [m.content for m in facts[:2]],
                "traits": len(facts),
                "common": common,
                "reason": (
                    "Your twins may connect over " + ", ".join(common) + "."
                    if common
                    else "Mutual preferences, intention and city fit. Their twin might surprise yours."
                ),
            }
        )
    return {
        "candidates": result[:12],
        "reason": ""
        if result
        else "No one matches both ways yet. Search below to see who's close.",
        "blocked": False,
    }


def had_coffee(db, u, p):
    """These two have finished a café date that still counts, and something has changed since. Asking again before
    that is the same request, and must find the same date rather than start another."""
    pair = or_((Scene.a == u.id) & (Scene.b == p.id), (Scene.a == p.id) & (Scene.b == u.id))
    again = scene_key(u.id, p.id, "cafe", u.memory_version, p.memory_version)
    return any(introducible(s) and s.a_version != CLOSED and s.dedupe_key != again
               for s in db.scalars(select(Scene).where(pair, Scene.status == "completed")))


def choose_type(db, u, p, venue):
    """Validate a date type, or let the two agents pick one from what they share."""
    from .date_types import DATE_TYPES, pick

    if venue in DATE_TYPES:
        return venue
    if venue not in ("auto", ""):
        raise HTTPException(422, "Unknown date type.")
    if p and not had_coffee(db, u, p):
        return "cafe"  # only a café date can lead to an introduction, so two twins start there
    themes = preview_resonance(memories(db, u.id, True), memories(db, p.id, True), limit=20) if p else []
    return pick(themes, f"{u.id}:{p.id if p else ''}:{u.memory_version}")


def still_here(db, *ids):
    """True if none of these accounts has been deleted. Until this request commits, none can be: a deletion waits."""
    here = db.scalars(select(User.id).where(User.id.in_(ids)).order_by(User.id).with_for_update(read=True, key_share=True))
    return len(here.all()) == len(set(ids))


def queue_scene(db, u, p, venue, waive=False):
    venue = choose_type(db, u, p, venue)
    waived_by = u.id if waive and p and not prefs_ok(u, p) else None
    if not eligible(db, u, p, waived_by) or not u.age_verified or not p.age_verified:
        raise HTTPException(409, "Both people must be eligible, verified and opted in.")
    refused = db.scalar(
        select(Scene.id)
        .where(Scene.a == u.id, Scene.b == p.id, Scene.status == "declined", Scene.created > time.time() - 14 * 86400)
        .limit(1)
    )
    if refused:
        # Saying no should hold for a while, or inviting again becomes a way to pester someone.
        raise HTTPException(409, "They aren't free for a date right now. Try someone else for a while.")
    key = scene_key(u.id, p.id, venue, u.memory_version, p.memory_version)
    existing = db.scalar(select(Scene).where(Scene.dedupe_key == key))
    if existing:
        return existing.id, False
    if not may_start_virtual(db, u):
        raise HTTPException(409, "Turn on virtual dates in the Twin Permission Center before your twin can go.")
    quota(db, "scene:" + u.id, 5, "Your twin has been out enough for one day. It can go again tomorrow.")
    if not still_here(db, u.id, p.id):
        raise HTTPException(409, "They aren't free for a date right now.")
    s = Scene(
        a=u.id,
        b=p.id,
        venue=venue,
        a_version=u.memory_version,
        b_version=p.memory_version,
        dedupe_key=key,
        waived_by=waived_by,
        status="queued" if may_auto_join(db, p) else "invited",
    )
    try:
        db.add(s)
        db.flush()
        db.add_all(
            [
                Participation(scene_id=s.id, user_id=u.id),
                Participation(scene_id=s.id, user_id=p.id),
            ]
        )
        log(db, u, "scene_queued", s.id)
        db.commit()
    except IntegrityError:
        db.rollback()  # Also refunds the losing request's quota increment.
        existing = db.scalar(select(Scene).where(Scene.dedupe_key == key))
        if existing:
            return existing.id, False
        raise HTTPException(409, "The experience changed. Please try again.")
    return s.id, True


def tell_invited(db, background, sid):
    s = db.scalar(select(Scene).where(Scene.id == sid).with_for_update())  # gone if they have just left
    if s and s.status == "invited":
        tell(db, background, s.b, "invited", sid)
    db.commit()


def tell(db, background, user_id, kind, sid):
    """Email them about it, if they asked for that. Call before the commit; it is sent after the response."""
    mail = updates.prepare(db, user_id, kind, sid)
    if mail:
        background.add_task(updates.deliver, mail)


@app.post("/api/scenes")
def start_scene(body: StartScene, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    u = me(request, db, True)
    partner = handles.resolve(u.id, body.partner_id)
    sid, new = queue_scene(db, u, db.get(User, partner) if partner else None, body.venue, body.waive)
    if new:
        tell_invited(db, background, sid)
    return {"id": sid}


@app.post("/api/scenes/{sid}/respond")
def respond(sid: str, body: Respond, request: Request, db: Session = Depends(get_db)):
    """The invited person accepts or declines before their agent goes on the date."""
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    hold(db, s)  # it may be cancelled at this very moment
    if s.b != u.id or s.status != "invited":
        raise HTTPException(409, "There's no open invitation here.")
    if body.accept and not may_start_virtual(db, u):
        raise HTTPException(409, "Turn on virtual dates in your permissions before accepting.")
    s.status = "queued" if body.accept else "declined"
    if not body.accept:
        s.dedupe_key = None
    log(db, u, "invite_" + ("accepted" if body.accept else "declined"), sid)
    db.commit()
    return scene_data(db, s, u)


@app.put("/api/settings")
def settings(body: SettingsInput, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    if body.auto_accept is not None:
        u.auto_accept = body.auto_accept
    if body.public_dates is not None:
        u.public_dates = body.public_dates
    if body.email_updates is not None:
        u.studio = {**(u.studio or {}), "email_updates": body.email_updates}
    if body.contact is not None:
        u.contact = body.contact.strip()
    db.commit()
    return own_profile(u)


@app.get("/api/search")
def search(
    request: Request,
    q: str = "",
    intent: str = "",
    db: Session = Depends(get_db),
):
    """Search the local pool. Only people whose own preferences include you are ever shown.
    Matches fit both ways; "outside" people fit theirs but not your age range or must-haves."""
    u = me(request, db)
    blocker = discovery_blocker(db, u)
    if blocker:
        return {"matches": [], "outside": [], "hidden": 0, "blocked": True, "reason": blocker}

    own = memories(db, u.id, True)
    q = q.strip().lower()[:60]
    matches, outside, hidden = [], [], 0
    for p in db.scalars(
        select(User)
        .where(User.city.in_(reach(u)), User.discovery == True, User.email_verified == True, User.disabled == False, User.id != u.id)
        .order_by(User.created)
        .limit(500)
    ):
        if not cities_fit(u, p) or not p.age_verified:
            continue  # they only meet people in their own city, so they aren't part of this pool
        if not base_ok(db, u, p) or not prefs_ok(p, u):
            hidden += 1  # their side (or a rule nobody can waive) says no: never shown
            continue
        facts = memories(db, p.id, True)
        # The public search surface is deliberately limited to already visible intent
        # and one current, shareable, screened fact. Never read the raw profile here.
        if q and not any(q in fact.content.lower() for fact in facts):
            continue
        if intent and p.intent != intent:
            continue
        common = preview_resonance(own, facts)
        card = {
            **anonymous_profile(p, u.id),
            "preview": [m.content for m in facts[:2]],
            "traits": len(facts),
            "common": common,
            "reason": "Your twins may connect over " + ", ".join(common) + "." if common else "",
        }
        reasons = outside_reasons(u, p)
        if reasons:
            outside.append({**card, "outside": reasons})
        else:
            matches.append(card)
    return {"matches": matches[:30], "outside": outside[:30], "hidden": hidden, "blocked": False, "reason": ""}


def still_open(db, s, u):
    """A date with this person is under way, waiting for a decision, or already said yes to."""
    if s.status in ("invited", "queued", "running"):
        return True
    if s.status != "completed" or stale(db, s, db.get(User, s.a), db.get(User, s.b)):
        return False
    decision = db.scalar(
        select(Participation.decision).where(Participation.scene_id == s.id, Participation.user_id == u.id)
    )
    return decision != "pass"


def _sent_out(started):
    """What really happened: some go straight away, others have to be accepted first."""
    asked = sum(s["asked"] for s in started)
    going = len(started) - asked
    parts = []
    if going:
        parts.append(f"Your twin is heading out on {going} date{'s' if going != 1 else ''}.")
    if asked:
        parts.append(f"{asked} invitation{'s' if asked != 1 else ''} sent. The date starts when they say yes.")
    return " ".join(parts)


@app.post("/api/agent/explore")
def explore(body: Explore, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Send my agent out: it picks partners it hasn't met at this memory version."""
    u = me(request, db, True)
    blocker = discovery_blocker(db, u)
    if blocker:
        raise HTTPException(409, blocker)
    met = set()
    for sc in db.scalars(
        select(Scene).where(
            or_(Scene.a == u.id, Scene.b == u.id), Scene.status != "failed"
        )
    ):
        other = sc.b if sc.a == u.id else sc.a
        mine = sc.a_version if sc.a == u.id else sc.b_version
        if mine == u.memory_version or still_open(db, sc, u):
            met.add(other)
    own = memories(db, u.id, True)
    pool = [
        (len(preview_resonance(own, facts)), p)
        for p, facts in eligible_partners(db, u, ahead=True)
        if p.id not in met
    ]
    pool.sort(key=lambda x: -x[0])
    readahead.forget(db)  # that was only to choose whom to ask: each invitation below checks the database as it is now
    started = []
    for i, (_, p) in enumerate(pool[: body.count]):
        u = me(request, db, True)
        try:
            sid, new = queue_scene(db, u, p, "auto")
        except HTTPException as exc:
            if exc.status_code == 429 and started:
                break
            if exc.status_code == 409:
                continue  # this one can't be asked right now; the next may
            raise
        if new:
            tell_invited(db, background, sid)
            # never their real name before both share
            started.append({"id": sid, "partner": twin_alias(p), "asked": db.scalar(select(Scene.status).where(Scene.id == sid)) == "invited"})
    return {
        "started": started,
        "message": (
            _sent_out(started)
            + ("" if own else " It has nothing you've said it may mention yet, so it will keep things light.")
            if started
            else (
                "Your twin has already met everyone available. Check back soon, or teach it something new."
                if met
                else "No one nearby matches your preferences yet. Try a wider age range or fewer must-haves."
            )
        ),
    }


@app.get("/api/scenes")
def scenes(request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    result = []
    rows = db.scalars(
        select(Scene)
        .where(or_(Scene.a == u.id, Scene.b == u.id))
        .order_by(Scene.created.desc())
        .limit(50)
    )
    for s in readahead.scenes(db, u, rows):
        if scene_ok(db, s):
            result.append(scene_data(db, s, u))
    return result


@app.get("/api/dates")
def dates(
    request: Request,
    q: str = "",
    status: str = "",
    type: str = "",
    sort: str = "new",
    offset: int = 0,
    limit: int = 30,
    db: Session = Depends(get_db),
):
    """Every date your agent has been on, paginated and filterable (scales to thousands)."""
    u = me(request, db)
    limit, offset = max(1, min(limit, 100)), max(0, offset)
    query = select(Scene).where(or_(Scene.a == u.id, Scene.b == u.id))
    if type:
        query = query.where(Scene.venue == type)
    if status in ("queued", "running", "completed", "failed", "invited", "declined"):
        query = query.where(Scene.status == status)
    rows = []
    q = q.strip().lower()
    for s in readahead.scenes(db, u, db.scalars(query.order_by(Scene.created.desc()).limit(5000))):
        if not scene_ok(db, s):
            continue
        d = scene_data(db, s, u)
        if q and q not in d["partner"]["name"].lower():
            continue
        if status == "waiting" and not (d["can_connect"] and d["mine"]["decision"] == "pending"):
            continue
        if status == "mutual" and not d["revealed"]:
            continue
        if status == "chat" and d["chat"] != "open":
            continue
        rows.append(d)
    total = len(rows)
    page = rows[offset : offset + limit]
    for d in page:  # the list doesn't need full transcripts
        d["output"] = (
            {"assessment": {k: v for k, v in d["output"]["assessment"].items() if k in ("shared",)}}
            if d["output"].get("assessment")
            else {}
        )
    return {"items": page, "total": total, "offset": offset, "limit": limit}


def live_agent(u, shown=True):
    """What anyone else sees of a twin on the island: an anonymous illustrated twin. Never a name, real face or
    gender."""
    if not shown or not u or not u.discovery or u.disabled:
        return {"name": "Twin", "hue": 260, "face": None}
    return {"name": "Twin", "hue": hue(u), "face": twin_face(u)}


def watchable(a, b):
    """Both members opted in to visitors watching their agents' dates."""
    return bool(a and b and a.public_dates and b.public_dates and a.discovery and b.discovery and not a.disabled and not b.disabled)


def live_dates(db, u, active):
    """Who is on which island right now. Each island has 2-3 spots; extra dates wait for a free one."""
    from .date_types import DATE_TYPES, resolve, spot_for

    taken: dict[str, set[int]] = {}
    out = []
    for s in sorted(active, key=lambda s: s.started or s.created):
        t = resolve(s.venue)
        n = len(DATE_TYPES[t]["spots"])
        used = taken.setdefault(t, set())
        want = spot_for(t, s.id)
        spot = next((x % n for x in range(want, want + n) if x % n not in used), None)
        if spot is not None:
            used.add(spot)
        a, b = db.get(User, s.a), db.get(User, s.b)
        began = s.started or s.created
        # Someone who isn't signed in sees who is dating whom only if both said visitors may.
        shown = bool(u) or watchable(a, b)
        out.append({
            "id": s.id,
            "type": t,
            "spot": spot,  # None: waiting for a free spot on that island
            "status": s.status,
            "started": began,
            "step": min(3, int(max(0, time.time() - began) // 12)) if s.status == "running" else 0,
            "mine": bool(u) and u.id in (s.a, s.b),
            "public": watchable(a, b),
            "a": live_agent(a, shown),
            "b": live_agent(b, shown),
        })
    return out


def island_activity(db, u):
    """Island-wide activity: counts plus the dates happening right now (agent names only, never private conversations)."""
    from .date_types import DATE_TYPES

    day = time.time() - 86400
    active = db.scalars(select(Scene).where(Scene.status.in_(["queued", "running"]))).all()
    today = db.scalar(select(func.count()).select_from(Scene).where(Scene.created >= day)) or 0
    done_today = db.scalars(select(Scene.venue).where(Scene.status == "completed", Scene.created >= day)).all()
    by_type = {k: 0 for k in DATE_TYPES}
    for venue in [s.venue for s in active] + list(done_today):
        if venue in by_type:
            by_type[venue] += 1
    agents = db.scalar(select(func.count()).select_from(User).where(User.discovery == True, User.disabled == False)) or 0
    # Read everyone who is out in one go. Held here until the list is made, so that it finds them.
    out = db.scalars(select(User).where(User.id.in_({i for s in active for i in (s.a, s.b)}))).all() if active else []
    shown = live_dates(db, u, active)
    del out
    # Real dates stay on top. The filler sits underneath only while agents are quiet.
    staged = not active
    if staged or not u:  # a visitor came to see an example, whoever else is out
        from .ambient import filler_dates

        shown = [*shown, *filler_dates()]
    # Counts are only ever of real people and real dates. "simulated" makes the apps label the filler as a demo.
    return {
        "agents": agents,
        "active": len(active),
        "today": today,
        "by_type": by_type,
        "live": shown,
        "simulated": staged,
    }


@app.get("/api/island")
def island(request: Request, db: Session = Depends(get_db)):
    return island_activity(db, me(request, db))


_public_island = {}


@app.get("/api/public/island")
def public_island(db: Session = Depends(get_db)):
    """The same view for visitors who are not signed in. Anyone can ask, so production works it out every few seconds."""
    cached = _public_island.get("data")
    if not PRODUCTION or not cached or time.monotonic() - _public_island["at"] > 5:
        _public_island["data"] = cached = island_activity(db, None)
        _public_island["at"] = time.monotonic()
    return cached


@app.get("/api/public/dates/{sid}")
def public_date(sid: str, db: Session = Depends(get_db)):
    """Watch a date without signing in, only when both members chose to allow it."""
    from .date_types import resolve

    s = db.get(Scene, sid)
    a, b = (db.get(User, s.a), db.get(User, s.b)) if s else (None, None)
    if not s or s.status not in ("queued", "running", "completed") or not watchable(a, b):
        raise HTTPException(404, "This date is private.")
    # Watchers see two anonymous twins and where the date is up to. What the twins say stays with their owners.
    return {
        "id": s.id,
        "type": resolve(s.venue),
        "status": s.status,
        "a": live_agent(a),
        "b": live_agent(b),
        "lines": [],
        "private": True,
    }


@app.get("/api/scenes/{sid}")
def scene(sid: str, request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    s, a, b = get_scene(db, sid, u)
    return scene_data(db, s, u)


def _both_accepted(db, sid):
    parts = db.scalars(select(Participation).where(Participation.scene_id == sid)).all()
    return len(parts) == 2 and all(p.reviewed and p.decision == "accept" for p in parts)


@app.put("/api/scenes/{sid}/participation")
@off_main_loop
async def participate(
    sid: str,
    body: Participate,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    _may_decide(db, s, a, b)
    if body.decision == "accept" and not body.reviewed:
        raise HTTPException(422, "Read your twin's conversation before you choose to share your profile.")
    if contains_contact(body.contribution):
        raise HTTPException(
            422,
            "Contact details can't be shared here. If you both start a private chat, you can talk there.",
        )
    quota(db, "decide:" + u.id, 120)
    db.commit()
    if body.contribution.strip():
        await moderate(body.contribution)
    db.rollback()
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    hold(db, s)
    _may_decide(db, s, a, b)
    part = _part(db, sid, u.id)
    part.reviewed = body.reviewed
    part.contribution = body.contribution
    part.decision = body.decision
    part.next_step = body.next_step
    log(db, u, "human_" + body.decision, sid)
    db.flush()
    if _both_accepted(db, sid) and not stale(db, s, a, b):
        s.revealed = time.time()  # both said yes: each now sees the other's limited profile
        log(db, u, "profiles_revealed", sid)
        tell(db, background, b.id if u.id == a.id else a.id, "revealed", sid)
    db.commit()
    return scene_data(db, s, u)


def hold(db, s):
    """Both people's choices on one date are read and written one request at a time. Without this, two people
    saying yes at the same moment each miss the other's yes (PostgreSQL reads what was committed), and the profiles
    or the chat would never open. Deleting an account waits here too, so nothing is written to an erased date."""
    # An update that changes nothing locks the row on SQLite too, where "for update" does nothing.
    if not db.execute(update(Scene).where(Scene.id == s.id).values(started=Scene.started)).rowcount:
        raise HTTPException(404)
    db.refresh(s)


def _part(db, sid, user_id):
    return db.scalar(select(Participation).where(Participation.scene_id == sid, Participation.user_id == user_id))


def _may_decide(db, s, a, b):
    if s.status != "completed" or stale(db, s, a, b):
        raise HTTPException(409, "Something on this date changed, so it can't lead to an introduction. Your twin can go again.")
    if not introducible(s):
        raise HTTPException(409, "Only café dates can lead to an introduction. This one stays between the twins.")
    if s.revealed:
        raise HTTPException(409, "You've both shared your profiles already. To stop here, withdraw.")


class ChatChoice(Strict):
    start: bool


@app.post("/api/scenes/{sid}/chat")
def choose_chat(sid: str, body: ChatChoice, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Step two: after seeing each other's profiles, each chooses "Start a private chat". It opens when both have."""
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    hold(db, s)
    view = scene_data(db, s, u)
    if view["chat"] == "open":
        return view
    if view["chat"] == "closed":
        raise HTTPException(409, "This chat was closed.")
    if not view["revealed"]:
        raise HTTPException(409, "You can start a chat after you've both shared your profiles.")
    if view["stale"]:
        raise HTTPException(409, "Something on this date changed, so a chat can't start from it.")
    _part(db, sid, u.id).chat_ok = body.start
    log(db, u, "chat_" + ("requested" if body.start else "unrequested"), sid)
    db.flush()
    parts = db.scalars(select(Participation).where(Participation.scene_id == sid)).all()
    if len(parts) == 2 and all(p.chat_ok for p in parts):
        s.chat = "open"
        log(db, u, "chat_opened", sid)
        tell(db, background, b.id if u.id == a.id else a.id, "chat", sid)
        if a.mind_id and b.mind_id and external_allowed(db, a) and external_allowed(db, b):
            enqueue_mind(db, a.id, "link_pair", pair_payload(a, b), coalesce=False)
    db.commit()
    return scene_data(db, s, u)


@app.post("/api/scenes/{sid}/withdraw")
def withdraw(sid: str, request: Request, db: Session = Depends(get_db)):
    """Say no, at any point. Before a reveal it cancels it; after, the profiles stop showing and any chat closes.
    A profile the other person already saw can't be unseen."""
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    hold(db, s)
    part = _part(db, sid, u.id)
    part.decision = "pass"
    part.chat_ok = False
    was_open = s.chat == "open"
    if s.revealed or was_open:
        s.chat = "closed"
    if was_open and a.mind_id and b.mind_id:
        enqueue_mind(db, a.id, "unlink_pair", pair_payload(a, b), coalesce=False)
    log(db, u, "introduction_withdrawn", sid)
    db.commit()
    return scene_data(db, s, u)


def _direct_rows(db, sid, user_id):
    rows = db.scalars(
        select(DirectMessage)
        .where(DirectMessage.scene_id == sid)
        .order_by(DirectMessage.created)
    ).all()
    return [
        {"id": m.id, "mine": m.sender_id == user_id, "text": m.content, "created": m.created}
        for m in rows
    ]


@app.get("/api/scenes/{sid}/messages")
def direct_history(sid: str, request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    s, a, b = get_scene(db, sid, u)
    if not chat_open(db, s, a, b):
        raise HTTPException(409, "You can talk once you've both chosen to start a private chat.")
    return _direct_rows(db, sid, u.id)


@app.post("/api/scenes/{sid}/messages")
@off_main_loop
async def direct_send(
    sid: str, body: DirectText, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    if not chat_open(db, s, a, b):
        raise HTTPException(409, "You can talk once you've both chosen to start a private chat.")
    if not plain(body.text):
        raise HTTPException(422, "Write something first.")
    quota(db, "dm:" + u.id, 80)
    db.commit()
    await moderate(body.text)
    db.rollback()
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    hold(db, s)
    if not chat_open(db, s, a, b):
        raise HTTPException(409, "This chat is closed.")
    message = DirectMessage(scene_id=sid, sender_id=u.id, content=body.text.strip())
    db.add(message)
    log(db, u, "direct_message", sid)
    other = b.id if u.id == a.id else a.id
    talking = db.scalar(select(DirectMessage.id).where(
        DirectMessage.scene_id == sid, DirectMessage.sender_id == other, DirectMessage.created > time.time() - 900).limit(1))
    if not talking:  # someone who wrote in the last 15 minutes doesn't need an email
        tell(db, background, other, "message", sid)
    db.commit()
    return {"id": message.id, "mine": True, "text": message.content, "created": message.created}


@app.post("/api/scenes/{sid}/feedback")
def feedback(sid: str, body: Feedback, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    s, a, b = get_scene(db, sid, u)
    if not scene_data(db, s, u)["mutual"]:
        raise HTTPException(409, "Feedback opens after mutual acceptance.")
    p = db.scalar(
        select(Participation).where(
            Participation.scene_id == sid, Participation.user_id == u.id
        )
    )
    db.refresh(p, with_for_update=True)
    p.feedback = {**(p.feedback or {}), **body.model_dump()}
    log(db, u, "outcome_reported", sid)
    db.commit()
    return {"ok": True}


@app.get("/api/insights")
def insights(request: Request, db: Session = Depends(get_db)):
    """What my agent has learned across every date, plus how well it knows me."""
    from .ai import CATEGORIES
    from .resonance import DIMENSIONS, GROWTH, CATEGORY_DIM

    u = me(request, db)
    approved = memories(db, u.id)
    shareable = [m for m in approved if m.visibility == "shareable"]
    coverage = {c: sum(m.category == c for m in approved) for c in CATEGORIES}
    knowledge = round(
        100
        * (
            0.6 * sum(1 for c in CATEGORIES if coverage[c]) / len(CATEGORIES)
            + 0.4 * min(len(approved), 14) / 14
        )
    )
    dates, dims, shared, explore_, growth, learned = [], {}, {}, [], [], []
    venues = {}
    accepted = mutual = 0
    for sc in db.scalars(
        select(Scene)
        .where(or_(Scene.a == u.id, Scene.b == u.id), Scene.status == "completed")
        .order_by(Scene.created.desc())
        .limit(50)
    ):
        a, b = db.get(User, sc.a), db.get(User, sc.b)
        if not scene_ok(db, sc, a, b):
            continue
        data = scene_data(db, sc, u)
        if data["mine"]["decision"] == "accept":
            accepted += 1
        mutual += data["revealed"]
        asm = (sc.output or {}).get("assessment")
        if not asm:
            continue
        persp = asm.get("perspectives", {}).get(u.id) or {}
        dates.append(
            {
                "id": sc.id,
                "partner": data["partner"]["name"],
                "hue": data["partner"]["hue"],
                "face": data["partner"]["face"],
                "partner_id": data["partner"]["id"],
                "venue": sc.venue,
                "created": sc.created,
                "stale": data["stale"],
            }
        )
        venues.setdefault(sc.venue, []).append(asm["score"])
        for d in asm["dimensions"]:
            if d.get("known", True):
                dims.setdefault(d["name"], []).append(d["score"])
        for t in asm.get("shared", []):
            shared[t] = shared.get(t, 0) + 1
        explore_ += asm.get("explore", [])
        if persp.get("growth"):
            growth.append(persp["growth"])
        for x in persp.get("learned_about_partner", [])[:2]:
            learned.append({"id": sc.id, "partner": data["partner"]["name"], "text": x})
    avg = {d: round(sum(v) / len(v)) for d, v in dims.items()}
    strengths = sorted(avg, key=lambda d: -avg[d])[:2]
    missing = [
        d
        for d in DIMENSIONS
        if d not in avg
        and not any(coverage.get(c) for c, dd in CATEGORY_DIM.items() if dd == d)
    ]
    tips = list(dict.fromkeys([GROWTH[d] for d in missing] + growth))[:4]
    feedbacks = [
        p.feedback
        for p in db.scalars(select(Participation).where(Participation.user_id == u.id))
        if p.feedback and "represented_accurately" in p.feedback
    ]
    return {
        "knowledge": knowledge,
        "coverage": coverage,
        "traits": {"approved": len(approved), "shareable": len(shareable)},
        "dates": dates,
        # Words, not numbers: which parts of life the twins covered, and where they found the most common ground.
        "discussed": sorted(avg),
        "strengths": strengths,
        "shared_themes": sorted(shared.items(), key=lambda x: -x[1])[:6],
        "explore": list(dict.fromkeys(explore_))[:4],
        "growth": tips,
        "learned": learned[:8],
        "best_venue": max(venues, key=lambda v: sum(venues[v]) / len(venues[v]))
        if venues
        else None,
        "funnel": {"dates": len(dates), "accepted": accepted, "mutual": mutual},
        "feedback": {
            "responses": len(feedbacks),
            "represented_accurately": sum(
                1 for f in feedbacks if f.get("represented_accurately")
            ),
        },
    }


@app.get("/api/blocks")
def blocked_members(request: Request, db: Session = Depends(get_db)):
    """The people this member blocked, as they knew them. Nobody else ever sees this list, or that they are on one."""
    u = me(request, db)
    when = dict(db.execute(select(Event.resource, func.max(Event.created)).where(Event.user_id == u.id, Event.kind == "blocked").group_by(Event.resource)).all())
    rows = []
    for row in db.scalars(select(Block).where(Block.owner == u.id)):
        other = db.get(User, row.target)
        if not other:
            continue
        pair = or_(and_(Scene.a == u.id, Scene.b == other.id), and_(Scene.a == other.id, Scene.b == u.id))
        met = db.scalar(select(Scene.id).where(pair, Scene.revealed > 0).limit(1))
        rows.append({"id": handles.seen_by(u.id, other.id), "name": other.name if met else twin_alias(other),
                     "alias": twin_alias(other), "hue": hue(other), "face": twin_face(other), "since": when.get(other.id)})
    return sorted(rows, key=lambda r: -(r["since"] or 0))


@app.delete("/api/blocks/{target}")
def unblock(target: str, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    target = handles.resolve(u.id, target)
    rows = db.scalars(select(Block).where(Block.owner == u.id, Block.target == target)).all() if target else []
    if not rows:
        raise HTTPException(404)
    quota(db, "unblock:" + u.id, 10)
    for row in rows:
        db.delete(row)
    end_dates(db, u.id, target)
    log(db, u, "unblocked", target)
    db.commit()
    # The same answer whether or not the other person has blocked this member too.
    return {"ok": True}


@app.post("/api/blocks/{target}")
def block(target: str, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    target = handles.resolve(u.id, target)
    if not target or target == u.id or not db.get(User, target):
        raise HTTPException(404)
    if not db.scalar(select(Block.id).where(Block.owner == u.id, Block.target == target).limit(1)):
        db.add(Block(owner=u.id, target=target))
    close_chats(db, or_(and_(Scene.a == u.id, Scene.b == target), and_(Scene.a == target, Scene.b == u.id)))
    other = db.get(User, target)
    if u.mind_id and other.mind_id:
        enqueue_mind(db, u.id, "unlink_pair", pair_payload(u, other), coalesce=False)
    log(db, u, "blocked", target)
    db.flush()
    if not still_here(db, u.id, target):
        raise HTTPException(404)
    db.commit()
    return {"ok": True}


@app.post("/api/reports")
def report(body: ReportInput, request: Request, db: Session = Depends(get_db)):
    u = me(request, db, True)
    quota(db, "report:" + u.id, 10)
    target = handles.resolve(u.id, body.target_id)
    if not target or target == u.id or not db.get(User, target):
        raise HTTPException(404)
    db.add(Report(owner=u.id, target=target, reason=body.reason))
    log(db, u, "report")
    db.commit()
    waiting, _ = alerts.reports_waiting(db)
    alerts.note("member_report", f"{waiting} open; read it in the operator console")
    return {"ok": True}


@app.get("/api/export")
def export(request: Request, db: Session = Depends(get_db)):
    u = me(request, db)
    return {
        "profile": own_profile(u),
        "memories": [
            fact_data(m)
            for m in db.scalars(select(Memory).where(Memory.user_id == u.id))
        ],
        "chat": [
            {"role": m.role, "content": m.content, "created": m.created}
            for m in db.scalars(select(Message).where(Message.user_id == u.id))
        ],
        "participations": [
            {
                "scene_id": p.scene_id,
                "contribution": p.contribution,
                "decision": p.decision,
                "feedback": p.feedback,
            }
            for p in db.scalars(
                select(Participation).where(Participation.user_id == u.id)
            )
        ],
        **_personality_export(db, u),
        **_private_export(db, u),
    }


def _private_export(db, u):
    """The rest of what is kept about them. Other people's words and reports made by others are not theirs to export."""
    from .db import CalibrationRun, ConsentRecord, StudioAnswer

    rows = lambda cls, column: db.scalars(select(cls).where(column == u.id))
    return {
        "answers": [{"question": r.field_id, "options": r.option_ids, "text": r.free_text, "status": r.status} for r in rows(StudioAnswer, StudioAnswer.user_id)],
        "permissions": [{"purpose": r.purpose, "granted": r.granted, "updated": r.updated} for r in rows(ConsentRecord, ConsentRecord.user_id)],
        "challenges": [{"id": r.scenario_id, "yours": r.owner_option, "why": r.owner_why, "twin": r.twin_option} for r in rows(CalibrationRun, CalibrationRun.user_id)],
        "messages_you_sent": [{"scene_id": m.scene_id, "text": m.content, "created": m.created} for m in rows(DirectMessage, DirectMessage.sender_id)],
        "dates": [
            {"id": s.id, "type": s.venue, "status": s.status, "created": s.created, "your_twin_said": [l.get("text", "") for l in (s.output or {}).get("dialogue", []) if l.get("speaker_id") == u.id]}
            for s in db.scalars(select(Scene).where(or_(Scene.a == u.id, Scene.b == u.id)))
        ],
        "blocked": [handles.seen_by(u.id, b.target) for b in rows(Block, Block.owner)],
        "reports_you_made": [{"about": handles.seen_by(u.id, r.target), "reason": r.reason, "created": r.created} for r in rows(Report, Report.owner)],
    }


def _personality_export(db, u):
    from .db import PersonalityProfile, PersonalityResponse, TwinCalibration

    profile = db.get(PersonalityProfile, u.id)
    return {
        "personality": {
            "responses": [
                {"item_id": r.item_id, "value": r.value, "answered": r.answered}
                for r in db.scalars(select(PersonalityResponse).where(PersonalityResponse.user_id == u.id))
            ],
            "profile": {
                "form": profile.form,
                "scores": profile.scores,
                "quality": profile.quality,
                "scope": profile.scope,
            }
            if profile
            else None,
            "calibrations": [
                {"created": r.created, "method": r.method, "status": r.status, "metrics": r.metrics}
                for r in db.scalars(select(TwinCalibration).where(TwinCalibration.user_id == u.id))
            ],
        },
        "hello_minds": {"mind_id": u.mind_id, "mind_email": u.mind_email} if u.mind_id else None,
        "hello_minds_connections": [
            {"status": c.status, "mind_id": c.mind_id, "permissions": c.scopes, "created": c.created}
            for c in db.scalars(select(MindConnection).where(MindConnection.user_id == u.id))
        ],
    }


@app.delete("/api/account")
def delete_account(
    body: DeleteAccount,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    u = me(request, db, True)
    if u.synthetic:
        raise HTTPException(
            409,
            "Use a test registration to exercise account deletion; demo identities are shared fixtures.",
        )
    quota(db, "delete:" + u.id, 10)
    db.commit()
    u = me(request, db, True)
    if not check_password(body.password, u.password):
        raise HTTPException(401, "Password is incorrect.")
    from . import erasure

    erasure.erase(db, u)  # also leaves the fingerprint that keeps it deleted after a backup is restored
    db.commit()
    response.delete_cookie("soulplex_session")
    return {"ok": True}


def operator(request, db, mutate=False):
    """Signed in as an operator, whether or not this session has passed the two-step check yet."""
    u, session = authenticate(request, db, mutate)
    if u.role != "admin":
        raise HTTPException(403, "Operator access required.")
    return u, session


def admin(request, db, mutate=False):
    """An operator whose session has passed the two-step check. Every operator page goes through here."""
    from . import mfa

    u, session = operator(request, db, mutate)
    if not mfa.proven(db, session.token):
        raise HTTPException(403, "two_step_required")
    return u


class TwoStepCode(Strict):
    code: str = Field(min_length=6, max_length=6)


@app.get("/api/admin/mfa")
def two_step_status(request: Request, db: Session = Depends(get_db)):
    from . import mfa

    u, session = operator(request, db)
    # "pending": a key was made on the server and its first code hasn't been typed yet.
    return {"enrolled": mfa.enrolled(db, u.id), "pending": mfa.pending(db, u.id), "proven": mfa.proven(db, session.token)}


@app.post("/api/admin/mfa/verify")
def two_step_verify(body: TwoStepCode, request: Request, db: Session = Depends(get_db)):
    from . import mfa

    u, session = operator(request, db, True)
    known = mfa.known_browser(db, u.id, request.cookies.get(mfa.DEVICE_COOKIE, ""))
    try:
        quota(db, "mfa_session:" + session.token, mfa.TRIES_PER_SESSION)
        if not known:
            quota(db, "mfa_new_browsers:" + u.id, mfa.TRIES_FROM_NEW_BROWSERS)
    except HTTPException:
        db.commit()
        if not known:
            alerts.note("admin_code_guessing", "tries from unknown browsers used up for today")
        raise HTTPException(429, "Too many tries. Sign out and in again, or try again tomorrow from a browser you've used before.")
    first = not mfa.enrolled(db, u.id)
    if not mfa.confirm(db, u, session.token, body.code):
        log(db, u, "two_step_failed")
        db.commit()
        raise HTTPException(401, "That code didn't work. Use the newest one from your authenticator app.")
    log(db, u, "two_step_enrolled" if first else "two_step_passed")
    token = None if known else mfa.remember_browser(db, u.id)
    db.commit()
    response = JSONResponse({"ok": True})
    if token:
        response.set_cookie(mfa.DEVICE_COOKIE, token, httponly=True, secure=PRODUCTION, samesite="strict",
                            max_age=mfa.DEVICE_DAYS * 86400, path="/api/admin")
    return response


def safety_setup(db):
    """What has to be in place before strangers meet: alerts that reach someone, and two named people who read reports."""
    waiting, hours = alerts.reports_waiting(db)
    return {
        "alerts": bool(alerts.webhook()),
        "worker_alerts": alerts.worker_status(db).get("alerts"),
        "first": os.getenv("SAFETY_FIRST", "").strip()[:80],
        "backup": os.getenv("SAFETY_BACKUP", "").strip()[:80],
        "notice": legal.ready(),
        "reply_hours": alerts.report_hours(),
        "open": waiting,
        "oldest_hours": round(hours, 1),
    }


@app.post("/api/admin/test-alert")
def test_alert(request: Request, db: Session = Depends(get_db)):
    """Sends one real alert and says whether the channel took it, so nobody finds out from a report that it doesn't."""
    admin(request, db, True)
    if not alerts.webhook():
        raise HTTPException(409, "No alert address is set. Set ALERT_WEBHOOK_URL on the web service and the worker.")
    quota(db, "test-alert", 20)
    db.commit()
    if not alerts._post(alerts.webhook(), "Soulplex test: alerts reach this channel. Reports from members will arrive here."):
        raise HTTPException(502, "The alert channel didn't accept the message. Check ALERT_WEBHOOK_URL.")
    return {"ok": True}


def email_hint(address):
    """n•••a@example.com"""
    name, _, host = address.partition("@")
    return name[:1] + "•••" + (name[-1:] if len(name) > 2 else "") + "@" + host


@app.get("/api/admin")
def dashboard(request: Request, db: Session = Depends(get_db)):
    admin(request, db)
    pilot = pilot_metrics(db)
    reported = report_counts(db)

    def people(uid):
        """Who a report is from or about, so that someone can act on it. None once they have deleted their account."""
        u = db.get(User, uid)
        return {"name": u.name, "email": u.email, "disabled": u.disabled, "verified": u.verified, "operator": u.role == "admin"} if u else None

    return {
        "safety": safety_setup(db),
        "early_access": early_access.waiting(db),
        "owner_reviews": pilot["owner_reviews"],
        "members": [
            {
                "id": u.id,
                "name": u.name,
                "city": u.city,
                # Two people can share a first name and a city, and the team approves one of them. Enough to tell them
                # apart, not a mailing list: the whole address is shown only for the two people in a report.
                "email_hint": email_hint(u.email),
                "age": u.age if u.age_verified else None,
                "joined": u.created,
                "verified": u.verified,
                "email_verified": u.email_verified,
                "disabled": u.disabled,
                "synthetic": u.synthetic,
                "identity_status": u.identity_status,
                "flags": suspicious(u, reported.get(u.id, 0)),
            }
            for u in db.scalars(select(User).order_by(User.created.desc()).limit(200))
        ],
        "reports": [
            {
                "id": r.id,
                "owner": r.owner,
                "target": r.target,
                "by": people(r.owner),
                "about": people(r.target),
                "reason": r.reason,
                "status": r.status,
                "created": r.created,
            }
            # What still needs a person comes first, the longest wait at the top.
            for r in db.scalars(
                select(Report).order_by(Report.status != "open", case((Report.status == "open", Report.created)), Report.created.desc()).limit(100)
            )
        ],
        "metrics": {
            "members": db.scalar(
                select(func.count()).select_from(User).where(User.synthetic == False)
            ),
            "completed_scenes": db.scalar(
                select(func.count())
                .select_from(Scene)
                .where(Scene.status == "completed")
            ),
            "human_accepts": db.scalar(
                select(func.count())
                .select_from(Participation)
                .where(Participation.decision == "accept")
            ),
            "onboarding_started": pilot["onboarding_started"],
            "previews": pilot["previews"],
            "mutual_accepts": pilot["mutual_accepts"],
            "fidelity_compared": pilot["fidelity"]["compared"],
            "thin_pools": len(pilot["thin_pools"]),
            "outcome_responses": len(
                {
                    (e.user_id, e.resource)
                    for e in db.scalars(
                        select(Event).where(Event.kind == "outcome_reported")
                    )
                }
            ),
        },
        "mode": "live",
    }


@app.get("/api/admin/ai-usage")
def ai_usage(request: Request, days: int = 7, db: Session = Depends(get_db)):
    """Model calls and tokens by feature and by what started them, to find what drains credits."""
    flush_usage()  # Before this request's session opens a transaction.
    admin(request, db)
    return usage_summary(db, max(1, min(days, KEEP_DAYS)))


@app.get("/api/admin/analytics")
def analytics(request: Request, days: int = 30, db: Session = Depends(get_db)):
    """Onboarding, dates, introductions, chats, retention and AI cost: counts and rates, nothing that names anyone."""
    from .analytics import report

    flush_usage()
    admin(request, db)
    return report(db, max(1, min(days, 90)))


@app.patch("/api/admin/users/{uid}")
def admin_user(
    uid: str, body: AdminEdit, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)
):
    operator = admin(request, db, True)
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404)
    if u.role == "admin":
        raise HTTPException(409, "Manage operators using the CLI.")
    if body.verified and not body.disabled and not u.email_verified:
        raise HTTPException(409, "The member must first verify their email.")
    approved = body.verified and not body.disabled and not u.verified
    u.verified = body.verified
    u.disabled = body.disabled
    if body.identity_status:
        u.identity_status = body.identity_status
    if body.disabled:
        close_introductions(db, u.id)
    log(db, operator, "operator_verified_or_suspended", uid)
    address = u.email
    db.commit()
    if approved and mail_ready():
        background.add_task(_send_approval, address)
    return {"ok": True}


def _send_approval(address):
    try:
        send_approval_email(address)
    except HTTPException:
        logging.warning("Approval email could not be delivered.")


@app.post("/api/admin/reports/{rid}/resolve")
def resolve(rid: str, request: Request, db: Session = Depends(get_db)):
    operator = admin(request, db, True)
    r = db.get(Report, rid)
    if not r:
        raise HTTPException(404)
    r.status = "resolved"
    log(db, operator, "report_resolved", rid)
    db.commit()
    return {"ok": True}


from .studio_api import router as studio_router
from .personality_api import router as personality_router
from .minds_api import router as minds_router
from .minds_connect_api import router as connect_router
app.include_router(updates.router)
app.include_router(early_access.router)
app.include_router(twin_talk.router)
app.include_router(errors.router)
from .mobile_web import router as mobile_router, phone_redirect, remember_choice

app.include_router(studio_router)
app.include_router(personality_router)
app.include_router(minds_router)
app.include_router(connect_router)
app.include_router(mobile_router)  # the phone web app, under /app

@app.get("/privacy", include_in_schema=False)
def privacy_notice():
    return HTMLResponse(legal.privacy())


@app.get("/terms", include_in_schema=False)
def terms_page():
    return HTMLResponse(legal.terms())


static = Path(os.getenv("STATIC_DIR", "../frontend/dist"))
if static.exists():
    app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")
    if (static / "models").exists():
        # 3D character models (GLB) and their models.json manifest
        app.mount("/models", StaticFiles(directory=static / "models"), name="models")

    @app.get("/")
    def home(request: Request):
        away = phone_redirect(request)
        if away:
            return away
        return remember_choice(request, FileResponse(static / "index.html"), PRODUCTION)

    @app.get("/EelmAPbh_400x400.jpg")
    def logo():
        icon = static / "EelmAPbh_400x400.jpg"
        if not icon.exists():
            raise HTTPException(404)
        return FileResponse(icon, media_type="image/jpeg")

    PUBLIC_FILES = {"start.js", "share.jpg", "favicon.png", "apple-touch-icon.png", "icon-192.png", "icon-512.png", "manifest.webmanifest", "EelmAPbh_400x400.jpg"}

    @app.get("/{name}")
    def public_file(name: str):
        """Logo icons and the web-app manifest (for "Add to home screen")."""
        if name in PUBLIC_FILES and (static / name).exists():
            return FileResponse(static / name, headers={"Cache-Control": "public, max-age=86400"},
                                media_type="text/javascript; charset=utf-8" if name.endswith(".js") else None)
        raise HTTPException(404)


@app.post("/api/transcribe")
@off_main_loop
async def transcribe(request: Request, db: Session = Depends(get_db)):
    from .ai import transcribe_audio

    u = me(request, db, True)
    if not u.email_verified:
        raise HTTPException(403, "Verify your email before using voice input.")
    quota(db, "voice:" + u.id, 10)
    db.commit()
    mime = request.headers.get("content-type", "").split(";")[0].strip()
    if mime not in ("audio/webm", "audio/mp4", "audio/ogg", "audio/wav", "audio/mpeg"):
        raise HTTPException(415, "Unsupported audio format.")
    raw = await request.body()
    if not raw:
        raise HTTPException(422, "Recording is empty.")
    result = await transcribe_audio(raw, mime)
    return {"text": result, "stored": False}
