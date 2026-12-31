"""Twin Studio routes. Frontend navigation never grants a permission by itself."""

from fastapi import APIRouter, Depends, HTTPException, Request
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .offloop import off_main_loop, on_minds_loop
from .ai import ProviderError, contains_contact
from .db import (
    CalibrationRun,
    ConsentRecord,
    DeletionRequest,
    Memory,
    Participation,
    Scene,
    StudioAnswer,
    get_db,
    now,
    uid,
)
from .security import log, quota
from .domain import retire_fact
from .places import valid_city
from .studio import (
    REQUIRED,
    NOTICE_VERSION,
    CONSENTS,
    SCHEMA_VERSION,
    answer_view,
    answers_for,
    apply_profile,
    calibration_view,
    cancel_queued,
    consents_for,
    decision_context,
    external_allowed,
    fidelity,
    granted,
    guidance_text,
    independent_answer,
    pilot_metrics,
    preview_lines,
    prompt_hash,
    scenario,
    sharing_off,
    schema,
    shareable_text,
    validate_answer,
    why_click,
)

router = APIRouter(prefix="/api")


class AnswerIn(BaseModel):
    option_ids: list[str] = Field(default=[], max_length=20)
    free_text: str = Field(default="", max_length=2000)
    status: str = "answered"
    mode: str = "taps"


class StateIn(BaseModel):
    step: str = Field(max_length=40)
    mode: str = Field(default="taps", max_length=20)


class AgeIn(BaseModel):
    adult: bool
    age: int | None = Field(default=None, ge=18, le=100)  # their own age; sign-up no longer asks for it


class RangeIn(BaseModel):
    age_min: int = Field(ge=18, le=100)
    age_max: int = Field(ge=18, le=100)
    city: str


class ScopeIn(BaseModel):
    field_id: str
    permission_scope: str


class PreviewIn(BaseModel):
    lines: list[str] = Field(default=[], max_length=60)


class ConsentIn(BaseModel):
    grants: dict[str, bool]


class ReviewIn(BaseModel):
    rating: str
    correction: str = ""


class RepresentIn(BaseModel):
    rating: Literal["yes", "somewhat", "no"]
    note: str = Field(default="", max_length=600)
    line: int | None = Field(default=None, ge=0, strict=True)
    answers: dict[str, Literal["yes", "somewhat", "no", "unsure", "short", "right", "long"]] = Field(default_factory=dict)


class VoiceIn(BaseModel):
    voice: Literal["warm", "direct", "playful", "slow", "curious", ""]
    previous: str = Field(max_length=20)


def _sync(db, user):
    """What the twin may say changed, so its Mind has to hear about it: also when something was taken back."""
    from .mind_sync import enqueue

    if user.mind_id and external_allowed(db, user):
        enqueue(db, user.id, "sync_persona")


async def _screen(text):
    from . import main

    if contains_contact(text):
        raise HTTPException(422, "Keep contact details out of what your twin knows.")
    await main.moderate(text)


def _external_changed(db, user, allowed):
    """Turning the external provider on wakes or re-enables the Mind; turning it off disables it."""
    from .mind_sync import enqueue
    from .minds_connect import begin_disconnect, live

    row = live(db, user.id)
    if row and not allowed:
        begin_disconnect(db, user, row)  # their own account: forget, switch off, and give the sign-in back
    if allowed:
        if row:
            return  # already connected; nothing to make on Soulplex's account
        if user.mind_id:
            enqueue(db, user.id, "set_enabled")
            enqueue(db, user.id, "sync_persona")
        else:
            enqueue(db, user.id, "awaken")
    elif user.mind_id:
        enqueue(db, user.id, "set_enabled")


def _me(request, db, mutate=False):
    from .main import me

    return me(request, db, mutate)


def _answers(db, user_id):
    return answers_for(db, user_id)


def _save_answer(db, user, field_id, body: AnswerIn):
    try:
        clean = validate_answer(field_id, body.option_ids, body.free_text, body.status)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    old_lines = set(preview_lines(_answers(db, user.id)))
    row = db.scalar(
        select(StudioAnswer).where(StudioAnswer.user_id == user.id, StudioAnswer.field_id == field_id)
    )
    if not row:
        row = StudioAnswer(user_id=user.id, field_id=field_id)
        db.add(row)
    else:
        if (row.status, row.option_ids, row.free_text or "") == (clean["status"], clean["option_ids"], clean["free_text"]):
            return row
        # An old sharing choice cannot authorize a new answer, even after a skip.
        linked = db.scalar(select(Memory).where(Memory.user_id == user.id, Memory.source_id == "studio:" + field_id))
        if linked:
            if linked.visibility == "shareable":
                retire_fact(db, user.id, linked.content)
            linked.visibility = "private"
            linked.status = "rejected"
            linked.version += 1
            user.memory_version += 1
        row.permission_scope = "private"
        row.answer_version += 1
    row.option_ids = clean["option_ids"]
    row.free_text = clean["free_text"]
    row.status = clean["status"]
    row.source = "owner"
    row.schema_version = SCHEMA_VERSION
    row.permission_scope = row.permission_scope or "private"
    row.updated = now()
    db.flush()
    current = _answers(db, user.id)
    apply_profile(user, current)
    for line in old_lines - set(preview_lines(current)):
        old = db.scalar(select(Memory).where(Memory.user_id == user.id, Memory.source_id == "studio:" + line[:80], Memory.content == line))
        if old and old.status != "rejected":
            if old.visibility == "shareable":
                retire_fact(db, user.id, old.content)
            old.status, old.visibility = "rejected", "private"
            old.version += 1
            user.memory_version += 1
    log(db, user, "studio_answer", field_id)
    return row


@router.get("/onboarding/schema")
def onboarding_schema():
    return schema()


@router.get("/onboarding")
def onboarding_state(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db)
    runs = db.scalars(select(CalibrationRun).where(CalibrationRun.user_id == user.id)).all()
    return {
        "studio": dict(user.studio or {}),
        "age_verified": bool(user.age_verified),
        "answers": [answer_view(row) for row in _answers(db, user.id)],
        "consents": {row.purpose: row.granted for row in consents_for(db, user.id)},
        "calibration": [calibration_view(row) for row in runs],
        "fidelity": fidelity(runs),
        "schema_version": SCHEMA_VERSION,
    }


@router.put("/onboarding/state")
def save_state(body: StateIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    studio = dict(user.studio or {})
    studio["step"] = body.step
    studio["mode"] = body.mode if body.mode in ("taps", "talk") else "taps"
    user.studio = studio
    log(db, user, "studio_resume", body.step)
    db.commit()
    return {"studio": studio}


@router.post("/onboarding/age")
def confirm_age(body: AgeIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    if body.age is not None:
        user.age = body.age
    if not body.adult or user.age < 18:
        raise HTTPException(422, "Soulplex is for adults. This check is separate from the ages you hope to meet.")
    user.age_verified = True
    studio = dict(user.studio or {})
    studio["step"] = "mode"
    user.studio = studio
    log(db, user, "age_verified")
    db.commit()
    return {"age_verified": True}


@router.put("/onboarding/range")
def save_range(body: RangeIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    if body.age_min > body.age_max:
        raise HTTPException(422, "The youngest age in your range has to come first.")
    if not valid_city(body.city):
        raise HTTPException(422, "Choose your country and a city from the list.")
    user.age_min = body.age_min
    user.age_max = body.age_max
    user.city = body.city
    _sync(db, user)
    log(db, user, "studio_range", body.city)
    db.commit()
    return {"age_min": user.age_min, "age_max": user.age_max, "city": user.city}


@router.put("/onboarding/answers/{field_id}")
def save_answer(field_id: str, body: AnswerIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    if field_id.startswith("Q01") or field_id == "Q02":
        if not user.age_verified:
            raise HTTPException(409, "Confirm that you are 18 or older before matching questions.")
    row = _save_answer(db, user, field_id, body)
    if field_id in ("Q01_gender", "Q01_seeking", "Q02"):
        _sync(db, user)
    db.commit()
    return answer_view(row)


class PageIn(BaseModel):
    step: str = Field(min_length=1, max_length=40)
    answers: dict[str, AnswerIn] = Field(default_factory=dict, max_length=20)
    age: int | None = Field(default=None, ge=18, le=100, strict=True)
    area: RangeIn | None = None


@router.put("/onboarding/page")
def save_page(body: PageIn, request: Request, db: Session = Depends(get_db)):
    """Commit the current screen and its next resume point together, or neither."""
    user = _me(request, db, True)
    if body.age is not None:
        user.age = body.age
        user.age_verified = True
        log(db, user, "age_verified")
    if not user.age_verified and (body.answers or body.area):
        raise HTTPException(409, "Confirm your age first.")
    if body.area:
        if body.area.age_min > body.area.age_max or not valid_city(body.area.city):
            raise HTTPException(422, "Check your city and age range.")
        user.age_min, user.age_max, user.city = body.area.age_min, body.area.age_max, body.area.city
    rows = [_save_answer(db, user, k, v) for k, v in body.answers.items()]
    if rows or body.area:
        _sync(db, user)
    user.studio = {**(user.studio or {}), "step": body.step, "mode": "taps"}
    log(db, user, "studio_resume", body.step)
    db.commit()
    return {"answers": [answer_view(row) for row in rows]}


@router.post("/onboarding/preview")
def make_preview(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    answers = _answers(db, user.id)
    lines = preview_lines(answers)
    studio = dict(user.studio or {})
    if set(REQUIRED) <= {row.field_id for row in answers if row.status == "answered"}:
        studio["previewed"] = True
    studio["step"] = "preview"
    user.studio = studio
    log(db, user, "studio_preview")
    db.commit()
    return {
        "lines": lines,
        "scored": False,
        "label": "This is a mirror of what you chose. It is not a personality reading, and it is not a fidelity score.",
    }


@router.post("/onboarding/preview/approve")
def approve_preview(body: PreviewIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    allowed = set(preview_lines(_answers(db, user.id)))
    saved = []
    for line in body.lines:
        text = line.strip()
        if not text or text not in allowed:
            raise HTTPException(422, "Only the preview lines can be saved, and you can delete one before saving.")
        existing = db.scalar(
            select(Memory).where(Memory.user_id == user.id, Memory.source_id == "studio:" + text[:80])
        )
        if existing:
            if existing.status == "rejected" and existing.content == text:
                existing.status, existing.visibility = "approved", "private"
                existing.version += 1
            saved.append(existing.id)
            continue
        memory = Memory(
            user_id=user.id,
            category="values",
            content=text,
            source_quote=text,
            source_id="studio:" + text[:80],
            status="approved",
            visibility="private",
        )
        db.add(memory)
        db.flush()
        saved.append(memory.id)
    if saved:
        user.memory_version += 1
    db.commit()
    return {"saved": saved, "visibility": "private"}


@router.put("/onboarding/facts/{field_id}")
def fact_scope(field_id: str, body: ScopeIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    result = _assign_scope(db, user, field_id, body)
    db.commit()
    return result


def _assign_scope(db, user, field_id, body):
    if field_id != body.field_id:
        raise HTTPException(422, "Check which detail you are changing.")
    if body.permission_scope not in ("private", "twin", "shareable"):
        raise HTTPException(422, "Choose private, twin only, or shareable.")
    if not granted(db, user, "allow_shareable_facts") and body.permission_scope == "shareable":
        raise HTTPException(409, "Turn on sharing approved facts before a fact can be shareable.")
    row = db.scalar(select(StudioAnswer).where(StudioAnswer.user_id == user.id, StudioAnswer.field_id == field_id))
    if not row or row.status != "answered":
        raise HTTPException(404, "There is no answered fact to permission.")
    row.permission_scope = body.permission_scope
    row.answer_version += 1
    from .studio import spoken

    text = spoken(field_id, row.option_ids)
    if "other" in row.option_ids and body.permission_scope != "private":
        raise HTTPException(422, "Custom answers stay private here. Review a general version in your Twin tab.")
    if body.permission_scope == "shareable":
        from .ai import private_detail, DETAIL_WARNING
        if private_detail(text, user):
            raise HTTPException(422, DETAIL_WARNING)
    linked = db.scalar(select(Memory).where(Memory.user_id == user.id, Memory.source_id == "studio:" + field_id))
    if linked and linked.visibility == "shareable" and (body.permission_scope, text) != ("shareable", linked.content):
        retire_fact(db, user.id, linked.content)
    if body.permission_scope == "private":
        if linked:
            linked.visibility = "private"
            linked.version += 1
    else:
        if not linked:
            linked = Memory(
                user_id=user.id,
                category="values",
                content=text,
                source_quote=text,
                source_id="studio:" + field_id,
                status="approved",
                visibility=body.permission_scope,
            )
            db.add(linked)
        else:
            linked.visibility = body.permission_scope
            linked.content = linked.source_quote = text
            linked.version += 1
            linked.status = "approved"
        # The private note that says the same thing would only show up beside it as a double.
        for line in preview_lines([row]):
            note = db.scalar(select(Memory).where(Memory.user_id == user.id, Memory.source_id == "studio:" + line[:80]))
            if note and note.id != linked.id and note.visibility != "shareable":
                note.status, note.version = "rejected", note.version + 1
    log(db, user, "fact_scope", field_id)
    user.memory_version += 1
    _sync(db, user)
    db.flush()
    return answer_view(row)


@router.post("/calibration/{scenario_id}/owner")
def lock_owner(scenario_id: str, body: AnswerIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    scene = scenario(scenario_id)
    if not scene:
        raise HTTPException(404, "Unknown challenge.")
    if body.status != "answered" or len(body.option_ids) != 1:
        raise HTTPException(422, "Choose one response.")
    allowed = {o["id"] for o in scene["options"]}
    if body.option_ids[0] not in allowed:
        raise HTTPException(422, "Choose one of the listed responses.")
    row = db.scalar(
        select(CalibrationRun).where(CalibrationRun.user_id == user.id, CalibrationRun.scenario_id == scenario_id)
    )
    if not row:
        row = CalibrationRun(user_id=user.id, scenario_id=scenario_id, unseen=scene["unseen"])
        db.add(row)
    changed = row.owner_locked and row.owner_option != body.option_ids[0]
    row.owner_option = body.option_ids[0]
    row.owner_why = (body.free_text or "")[:400]
    row.owner_locked = now()
    if changed:
        row.twin_option = ""
        row.twin_summary = ""
        row.twin_locked = 0
        row.twin_method = ""
        row.rating = ""
        row.prompt_hash = ""
    log(db, user, "calibration_owner", scenario_id)
    db.commit()
    return calibration_view(row, reveal=False)


@router.post("/calibration/{scenario_id}/run")
@on_minds_loop
async def run_twin(scenario_id: str, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    scene = scenario(scenario_id)
    if not scene:
        raise HTTPException(404, "Unknown challenge.")
    row = db.scalar(
        select(CalibrationRun).where(CalibrationRun.user_id == user.id, CalibrationRun.scenario_id == scenario_id)
    )
    if not row or not row.owner_locked:
        raise HTTPException(409, "Lock your own answer before your twin tries.")
    if row.twin_locked:
        return calibration_view(row)
    facts = [item["content"] for item in guidance_text(db, user.id)]
    corrections = [
        other.correction
        for other in db.scalars(select(CalibrationRun).where(CalibrationRun.user_id == user.id)).all()
        if other.correction and other.correction_status == "approved" and other.scenario_id != scenario_id
    ]
    context = decision_context(scene, facts, corrections)
    if "owner_option" in context or "owner_why" in context:
        raise HTTPException(500, "The twin prompt was refused because it included the held-out answer.")
    quota(db, "challenge:" + user.id, 30)
    db.commit()
    try:
        choice = await independent_answer(scene, context)
    except ProviderError as exc:
        raise HTTPException(503, str(exc)) from exc
    db.refresh(row)
    row.twin_option = choice.option_id
    row.twin_summary = choice.summary.strip()
    row.twin_locked = now()
    row.twin_method = "model"
    row.provider = "configured"
    row.prompt_hash = prompt_hash(context)
    row.context_version = user.memory_version
    log(db, user, "calibration_locked", scenario_id)
    db.commit()
    return calibration_view(row)


@router.post("/calibration/{scenario_id}/review")
def review_twin(scenario_id: str, body: ReviewIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    if body.rating not in ("yes", "somewhat", "no"):
        raise HTTPException(422, "Choose yes, somewhat, or no.")
    row = db.scalar(
        select(CalibrationRun).where(CalibrationRun.user_id == user.id, CalibrationRun.scenario_id == scenario_id)
    )
    if not row or not row.twin_locked:
        raise HTTPException(409, "There is no locked twin answer to review.")
    row.rating = body.rating
    note = body.correction.strip()
    if note:
        row.correction = note[:600]
        row.correction_status = "proposed"
        db.add(
            Memory(
                user_id=user.id,
                category="communication",
                content=note[:600],
                source_quote=note[:600],
                source_id="calibration:" + scenario_id + ":" + uid()[:8],
                status="proposed",
                visibility="private",
            )
        )
    log(db, user, "calibration_review", scenario_id)
    db.commit()
    return calibration_view(row)


@router.post("/calibration/{scenario_id}/correction")
@off_main_loop
async def approve_correction(scenario_id: str, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    row = db.scalar(
        select(CalibrationRun).where(CalibrationRun.user_id == user.id, CalibrationRun.scenario_id == scenario_id)
    )
    if not row or not row.correction:
        raise HTTPException(404, "There is no correction to approve.")
    if row.correction_status == "approved":
        return calibration_view(row)
    # From here on the twin is guided by this text, so it is checked like anything else it learns.
    quota(db, "correction:" + user.id, 30)
    text = row.correction
    db.commit()
    await _screen(text)
    db.refresh(row)
    if row.correction != text:
        raise HTTPException(409, "This correction changed. Refresh before approving it.")
    row.correction_status = "approved"
    db.add(
        Memory(
            user_id=user.id,
            category="communication",
            content=row.correction,
            source_quote=row.correction,
            source_id="calibration-approved:" + scenario_id,
            status="approved",
            visibility="twin",
        )
    )
    user.memory_version += 1
    log(db, user, "calibration_correction", scenario_id)
    db.commit()
    return calibration_view(row)


@router.get("/privacy/permissions")
def get_permissions(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db)
    stored = {row.purpose: row.granted for row in consents_for(db, user.id)}
    return {
        "notice_version": NOTICE_VERSION,
        "grants": {purpose: stored.get(purpose, False) for purpose, _label in CONSENTS},
        "external_status": "disabled" if not stored.get("allow_external_minds") else "authorized",
    }


@router.put("/privacy/permissions")
def put_permissions(body: ConsentIn, request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    step = (user.studio or {}).get("step")
    result = _set_permissions(db, user, body)
    # Changed outside setup, so setup stays where it was: a switch in Settings must not leave it "unfinished".
    user.studio = {**(user.studio or {}), "step": step}
    db.commit()
    return result


def _set_permissions(db, user, body):
    known = {purpose for purpose, _label in CONSENTS}
    sharing_was_off = sharing_off(db, user.id)
    for purpose, value in body.grants.items():
        if purpose not in known:
            raise HTTPException(422, "Unknown permission.")
        row = db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == user.id, ConsentRecord.purpose == purpose))
        if not row:
            row = ConsentRecord(user_id=user.id, purpose=purpose)
            db.add(row)
        row.granted = bool(value)
        row.notice_version = NOTICE_VERSION
        row.updated = now()
    off = {purpose for purpose, value in body.grants.items() if not value}
    if off & {"allow_virtual_interactions", "allow_matching"}:
        user.auto_accept = False if "allow_virtual_interactions" in off else user.auto_accept
        cancel_queued(db, user.id)  # a date that was waiting must not go ahead on a permission that is gone
    db.flush()
    if "allow_shareable_facts" in body.grants:
        if "allow_shareable_facts" in off and not sharing_was_off:
            from .domain import close_shared

            close_shared(db, user.id)
        _sync(db, user)
    if "allow_external_minds" in body.grants:
        _external_changed(db, user, bool(body.grants["allow_external_minds"]))
    studio = dict(user.studio or {})
    studio["step"] = "permissions"
    user.studio = studio
    log(db, user, "consent_updated")
    db.flush()
    return {"grants": {row.purpose: row.granted for row in consents_for(db, user.id)}}


class ChoiceIn(BaseModel):
    scope: str
    version: int


class ChoicesIn(ConsentIn):
    facts: dict[str, ChoiceIn] = Field(default_factory=dict, max_length=20)
    previous: dict[str, bool]


@router.put("/onboarding/choices")
def save_choices(body: ChoicesIn, request: Request, db: Session = Depends(get_db)):
    """Apply explicitly changed permissions and fact scopes in the same transaction."""
    from .db import User
    user = _me(request, db, True)
    db.scalar(select(User).where(User.id == user.id).with_for_update(key_share=True))
    current = {c.purpose: c.granted for c in consents_for(db, user.id)}
    conflict = "Your choices changed elsewhere. Close and reopen Twin Studio to review them."
    if any(current.get(k) != body.previous.get(k) for k in body.grants):
        raise HTTPException(409, conflict)
    for key, choice in body.facts.items():
        answer = db.scalar(select(StudioAnswer).where(
            StudioAnswer.user_id == user.id, StudioAnswer.field_id == key
        ).with_for_update())
        if not answer or answer.answer_version != choice.version:
            raise HTTPException(409, conflict)
    result = _set_permissions(db, user, body) if body.grants else {"grants": current}
    result["answers"] = [
        _assign_scope(db, user, key, ScopeIn(field_id=key, permission_scope=choice.scope))
        for key, choice in body.facts.items()
    ]
    db.commit()
    return result


@router.post("/privacy/revoke")
def revoke(request: Request, db: Session = Depends(get_db)):
    from .domain import close_introductions

    user = _me(request, db, True)
    for row in consents_for(db, user.id):
        if row.purpose != "notice_ack":
            row.granted = False
            row.updated = now()
    user.auto_accept = False
    user.discovery = False
    from .mind_sync import unlink_all

    db.flush()
    _external_changed(db, user, False)
    unlink_all(db, user)
    stopped = cancel_queued(db, user.id)
    close_introductions(db, user.id)
    user.memory_version += 1
    log(db, user, "consent_revoked")
    db.commit()
    return {"stopped": stopped, "external_status": "revoked"}


@router.get("/privacy/delete-status")
def delete_status(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db)
    row = db.get(DeletionRequest, user.id)
    return {"status": row.status if row else "none", "detail": row.detail if row else ""}


@router.post("/twin/authorize")
def authorize(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    missing = []
    if not user.age_verified:
        missing.append("age")
    if not user.email_verified:
        missing.append("email")
    if not granted(db, user, "allow_matching"):
        missing.append("matching")
    if not granted(db, user, "allow_virtual_interactions"):
        missing.append("virtual_dates")
    from .domain import has_face
    if not has_face(user):
        missing.append("face")
    if not user.discovery:
        missing.append("discovery")
    if not user.verified:
        missing.append("pilot")
    runs = db.scalars(select(CalibrationRun).where(CalibrationRun.user_id == user.id)).all()
    # The calibration game is optional now; consent and verification decide readiness.
    mode = "ready" if not missing else "private_only"
    if not external_allowed(db, user):
        mode = "local_only" if mode == "ready" else mode
    studio = dict(user.studio or {})
    studio["readiness"] = mode
    user.studio = studio
    db.commit()
    from .personality_api import readiness

    return {"readiness": mode, "missing": missing, "fidelity": fidelity(runs), "personality": readiness(db, user)}


@router.post("/trust/identity")
def request_identity(request: Request, db: Session = Depends(get_db)):
    user = _me(request, db, True)
    if user.identity_status != "verified":
        user.identity_status = "pending"
    log(db, user, "identity_requested")
    db.commit()
    return {"identity_status": user.identity_status}


@router.put("/twin/voice")
def voice(body: VoiceIn, request: Request, db: Session = Depends(get_db)):
    """Only an explicit owner action changes future tone. Ratings are never model input."""
    user = _me(request, db, True)
    db.refresh(user, with_for_update={"key_share": True})
    studio = dict(user.studio or {})
    current = studio.get("voice_adjustment", "")
    if current == body.voice:
        return {"voice": current}
    if current != body.previous:
        raise HTTPException(409, "Your voice setting changed. Refresh and try again.")
    if body.voice:
        studio["voice_adjustment"] = body.voice
    else:
        studio.pop("voice_adjustment", None)
    user.studio = studio
    user.memory_version += 1
    _sync(db, user)
    log(db, user, "owner_voice_changed")
    db.commit()
    return {"voice": body.voice}


@router.post("/scenes/{sid}/representation")
def representation(sid: str, body: RepresentIn, request: Request, db: Session = Depends(get_db)):
    from .domain import get_scene, stale
    from .studio import LENGTHS, REVIEW_FIELDS
    from .ai import private_detail

    user = _me(request, db, True)
    scene, a, b = get_scene(db, sid, user)
    if scene.status != "completed" or stale(db, scene, a, b) or scene.chat == "closed":
        raise HTTPException(409, "This replay is no longer available for review.")
    lines = (scene.output or {}).get("dialogue") or []
    idx = body.line
    if idx is not None and (idx >= len(lines) or lines[idx].get("speaker_id") != user.id):
        raise HTTPException(422, "Choose a line spoken by your own twin.")
    if set(body.answers) - {*REVIEW_FIELDS, "length"} or any((v in LENGTHS) != (k == "length") for k, v in body.answers.items()):
        raise HTTPException(422, "Check the review questions.")
    part = db.scalar(select(Participation).where(
        Participation.scene_id == sid, Participation.user_id == user.id
    ).with_for_update())
    if part is None:
        raise HTTPException(404)
    feedback = dict(part.feedback or {})
    feedback["represented"] = body.rating
    feedback["review_version"] = 1
    feedback["line"] = idx
    feedback["answers"] = body.answers
    # Legacy clients may propose a private correction. Never turn a date note into a fact.
    note = body.note.strip()
    if note and note != (part.contribution or "").strip() and note != feedback.get("correction"):
        if private_detail(note, user):
            raise HTTPException(422, "Leave out identifying details.")
        feedback["correction"] = note
        db.add(Memory(user_id=user.id, category="communication", content=note,
                      source_quote=note, source_id="date-correction:" + sid,
                      status="proposed", visibility="private"))
    if part.feedback != feedback:
        part.feedback = feedback
        log(db, user, "representation_saved", sid)
    db.commit()
    return {"feedback": feedback}
