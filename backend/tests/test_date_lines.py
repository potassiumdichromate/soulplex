"""A date survives one bad line, never keeps a line that broke a rule, and says which settings it ran with."""

import asyncio
import json
import logging

import httpx
import pytest

import app.ai as ai
import app.worker as worker

A = {"id": "a", "name": "Ana", "facts": [{"id": "fa", "content": "I bake on Sundays.", "category": "lifestyle"}]}
B = {"id": "b", "name": "Ben", "facts": []}
REAL_DIALOGUE = ai.run_dialogue  # the shared fixture swaps the worker's copy


@pytest.fixture()
def date(monkeypatch, caplog):
    """date(twist) plays a whole date against a stand-in for 0G. twist(kind, n, answer) may change or replace an answer."""
    for name in ("AI_BASE_URL", "AI_JSON_MODE", "AI_MAX_TOKENS", "AI_0G_TRUST_MODE", "MODERATION_PROVIDER", "MODERATION_API_KEY", "MODERATION_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "0g")
    monkeypatch.setenv("AI_API_KEY", "sk-SECRET")
    monkeypatch.setenv("AI_MODEL", "some-model")
    monkeypatch.setattr(ai, "_wait", lambda response: 0)
    monkeypatch.setattr(ai, "_object_mode", set())
    monkeypatch.setattr(ai, "_plain_mode", set())
    caplog.set_level(logging.INFO)
    seen = {"line": 0, "screen": 0, "screened": []}

    def play(twist=lambda kind, n, answer: None):
        seen.update(line=0, screen=0, screened=[])

        def handle(request):
            payload = json.loads(json.loads(request.content)["messages"][1]["content"])
            if "turn" in payload:
                kind, facts = "line", payload["your_facts"]
                answer = {"text": f"Turn {payload['turn']}.", "fact_ids": [f["id"] for f in facts[:1]]}
            else:
                kind, answer = "screen", {"flagged": False, "categories": []}
                seen["screened"].append(payload["text"])
            seen[kind] += 1
            replaced = twist(kind, seen[kind], answer)
            if replaced is not None:
                return replaced
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}]})

        monkeypatch.setattr(ai, "transport", httpx.MockTransport(handle))
        return asyncio.run(REAL_DIALOGUE("cafe", A, B))[0]["dialogue"]

    play.seen = seen
    return play


def change(kind, when, **fields):
    return lambda k, n, answer: answer.update(fields) if k == kind and n in when else None


def answer_with(kind, when, content, finish="stop"):
    reply = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}
    return lambda k, n, answer: httpx.Response(200, json=reply) if k == kind and n in when else None


BAD_LINES = [
    change("line", (1,), fact_ids=[]),  # the opening rests on a fact; later, one that is already told may rest
    change("line", (3,), fact_ids=["made-up"]),
    change("line", (3,), fact_ids=["fa", "fb"]),
    change("line", (3,), text="BAD call +971 50 123 4567"),
    change("screen", (3,), flagged=True),
    answer_with("line", (3,), "Sure, here it is"),
    answer_with("line", (3,), "", "length"),
    answer_with("screen", (3,), "looks fine"),
]


@pytest.mark.parametrize("twist", BAD_LINES)
def test_one_bad_answer_does_not_lose_the_date(date, twist):
    lines = date(twist)
    assert [x["text"] for x in lines] == [f"Turn {i}." for i in range(1, 9)]
    assert all(x["fact_ids"] == (["fa"] if x["speaker_id"] == "a" else []) for x in lines)
    assert date.seen["screen"] >= 8  # every line that was kept went through screening


@pytest.mark.parametrize("twist", [
    change("line", range(1, 99), fact_ids=["made-up"]),
    change("line", range(1, 99), text="Mail me at ana@example.com"),
    change("screen", range(1, 99), flagged=True),
    answer_with("line", range(1, 99), "Sure"),
])
def test_a_line_that_keeps_breaking_a_rule_ends_the_date(date, twist):
    with pytest.raises(ai.ProviderError):
        date(twist)
    assert date.seen["line"] == ai.LINE_TRIES


def test_a_rejected_line_never_reaches_screening_or_the_transcript(date):
    lines = date(change("line", (1,), text="Write to me: ana@example.com"))
    assert not any("example.com" in t for t in date.seen["screened"])
    assert not any("example.com" in x["text"] for x in lines)


def test_a_flag_is_not_screened_twice(date):
    with pytest.raises(ai.Flagged):
        date(change("screen", range(1, 99), flagged=True))
    assert date.seen["screen"] == ai.LINE_TRIES  # one verdict for each new line


def test_screening_that_never_answers_still_refuses(date):
    with pytest.raises(ai.ProviderError, match="Safety screening is unavailable"):
        date(answer_with("screen", range(1, 99), "looks fine"))
    assert date.seen["screen"] == 2


@pytest.mark.parametrize("status, code", [(503, "no_provider_for_trust_mode"), (429, "insufficient_quota"), (401, "invalid_api_key"), (404, "model_not_found")])
def test_a_wrong_setting_is_not_retried(date, status, code, caplog):
    with pytest.raises(ai.ProviderError):
        date(lambda k, n, a: httpx.Response(status, json={"error": {"code": code}}))
    assert date.seen["line"] == 1 and f"code={code}" in caplog.text


def test_the_log_says_which_rule_a_line_broke_without_the_line(date, caplog):
    date(change("line", (3,), text="BAD call +971 50 123 4567"))
    assert "reason=evidence_check code=contact" in caplog.text
    assert "971" not in caplog.text and "SECRET" not in caplog.text


def test_the_settings_in_use_are_described_without_keys(date, monkeypatch):
    monkeypatch.setenv("MODERATION_LLM_MODEL", "small-model")
    assert ai.describe() == "ai_config provider=0g host=router-api.0g.ai model=some-model screening=llm:small-model trust=private max_tokens=2000"
    for name in ("AI_PROVIDER", "MODERATION_LLM_MODEL"):
        monkeypatch.delenv(name)
    assert "provider=openai host=api.openai.com" in ai.describe() and "SECRET" not in ai.describe()


def test_the_worker_logs_its_own_reason_and_not_the_providers_words(client, login, monkeypatch, caplog):
    from sqlalchemy import select
    from app.db import Scene, SessionLocal, User

    login("maya")
    with SessionLocal() as db:
        me = db.scalar(select(User).where(User.email == "maya@demo.soulplex.local"))
        other = db.scalar(select(User).where(User.id != me.id))
        db.add(Scene(id="s1", a=me.id, b=other.id, venue="cafe", a_version=0, b_version=0, dedupe_key="k", status="queued", output={}))
        db.commit()

    async def broken(*args):
        raise ai.ProviderError("A Mind could not speak on this date. Vendor said: I bake on Sundays")

    monkeypatch.setattr(worker, "scene_ok", lambda *a: True)
    monkeypatch.setattr(worker, "run_dialogue", broken)
    asyncio.run(worker.process_one())
    assert "Scene job s1 failed (ProviderError) A Mind could not speak on this date" in caplog.text
    assert "Vendor" not in caplog.text
