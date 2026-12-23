"""Safety screening: survives a brief provider fault, never passes text without a clear verdict, and says why it failed."""

import asyncio
import json
import logging

import httpx
import pytest

import app.ai as ai

CLEAN = '{"flagged": false, "categories": []}'
SETTINGS = (
    "AI_PROVIDER", "AI_BASE_URL", "AI_JSON_MODE", "AI_MAX_TOKENS", "MODERATION_PROVIDER",
    "MODERATION_API_KEY", "MODERATION_URL", "MODERATION_MODEL", "MODERATION_LLM_MODEL",
)
TEXT = "I love to travel."


def chat(content=CLEAN, finish="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": finish}]})


def error(status, code="some_code", message="the text was: " + TEXT + " key sk-SECRET"):
    return httpx.Response(status, json={"error": {"code": code, "message": message}})


def openai(flagged=False):
    return httpx.Response(200, json={"results": [{"flagged": flagged}]})


@pytest.fixture()
def provider(monkeypatch, caplog):
    """answers(...) sets what the provider replies, in order; the last one repeats."""
    from app.db import init_db

    init_db()
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AI_API_KEY", "sk-SECRET")
    monkeypatch.setenv("AI_MODEL", "some-model")
    monkeypatch.setattr(ai, "_object_mode", set())
    monkeypatch.setattr(ai, "_plain_mode", set())
    monkeypatch.setattr(ai, "_wait", lambda response: 0)
    caplog.set_level(logging.WARNING, logger="soulplex.ai")

    class Provider:
        calls, queue = [], []

        def answers(self, *replies):
            self.calls, self.queue = [], list(replies)

        def handle(self, request):
            self.calls.append(request)
            reply = self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]
            if callable(reply):
                reply = reply(request)
            if isinstance(reply, Exception):
                raise reply
            return reply

        def log(self):
            return "\n".join(r.getMessage() for r in caplog.records if r.name == "soulplex.ai")

    p = Provider()
    monkeypatch.setattr(ai, "transport", httpx.MockTransport(p.handle))
    return p


@pytest.fixture()
def zero_g(provider, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "0g")
    return provider


def screen():
    asyncio.run(ai.moderate(TEXT))


def refused():
    with pytest.raises(ai.ProviderError, match="Safety screening is unavailable"):
        screen()


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_a_brief_fault_is_retried_on_both_paths(provider, monkeypatch, status):
    provider.answers(error(status), error(status), openai())
    screen()
    assert len(provider.calls) == 3
    monkeypatch.setenv("AI_PROVIDER", "0g")
    provider.answers(error(status), error(status), chat())
    screen()
    assert len(provider.calls) == 3


def test_an_unreachable_provider_is_retried_but_a_slow_one_is_not(zero_g):
    zero_g.answers(httpx.ConnectError("x"), chat())
    screen()
    zero_g.answers(httpx.ReadTimeout("x"), chat())
    refused()
    assert len(zero_g.calls) == 1 and "reason=ReadTimeout" in zero_g.log()


def test_retries_end_and_an_empty_quota_is_not_retried(provider):
    provider.answers(error(503))
    refused()
    assert len(provider.calls) == 3
    provider.answers(error(429, "insufficient_quota"))
    refused()
    assert len(provider.calls) == 1 and "reason=http_429 code=insufficient_quota" in provider.log()


@pytest.mark.parametrize("flagged", [None, "false", "", 0, [], {}])
def test_only_a_real_false_lets_text_through(provider, monkeypatch, flagged):
    provider.answers(openai(flagged))
    refused()
    monkeypatch.setenv("AI_PROVIDER", "0g")
    provider.answers(chat(json.dumps({"flagged": flagged, "categories": []})))
    refused()


@pytest.mark.parametrize("body", [{}, [], {"results": []}, {"results": None}, {"results": [{}]}, {"choices": []},
                                  {"choices": [{"message": None, "finish_reason": "stop"}]}, {"choices": None}, "ok", None])
def test_an_unreadable_answer_is_refused_not_crashed_on(provider, monkeypatch, body):
    provider.answers(httpx.Response(200, json=body))
    refused()
    monkeypatch.setenv("AI_PROVIDER", "0g")
    refused()


@pytest.mark.parametrize("content", ["", "sure, that is fine", "<think>flagged: false</think>", '{"flagged": false}',
                                     CLEAN + " and more", '{"flagged": false, "categories": [], "note": 1}'])
def test_the_model_must_answer_with_exactly_one_verdict(zero_g, content):
    zero_g.answers(chat(content))
    refused()


def test_a_flag_still_blocks_on_both_paths(provider, monkeypatch):
    provider.answers(openai(True))
    with pytest.raises(ai.ProviderError, match="needs review"):
        screen()
    monkeypatch.setenv("AI_PROVIDER", "0g")
    provider.answers(chat('<think>hm</think>{"flagged": true, "categories": ["scam"]}'))
    with pytest.raises(ai.ProviderError, match="needs review"):
        screen()


def test_a_model_without_response_format_is_still_validated(zero_g):
    def picky(request):
        return error(400) if "response_format" in json.loads(request.content) else chat()

    zero_g.answers(picky)
    screen()
    assert len(zero_g.calls) == 3
    assert "JSON Schema" in json.loads(zero_g.calls[-1].content)["messages"][0]["content"]
    screen()  # remembered
    assert len(zero_g.calls) == 4
    zero_g.answers(chat('{"flagged": "no"}'))
    refused()


def test_a_rejection_for_another_reason_teaches_nothing(zero_g):
    zero_g.answers(error(400))
    refused()
    assert len(zero_g.calls) == 3 and not ai._object_mode and not ai._plain_mode


def test_thinking_before_the_answer_is_ignored(zero_g):
    zero_g.answers(chat("<think>is it fine? yes</think>\n" + CLEAN))
    screen()


def test_blank_settings_mean_not_set(provider, monkeypatch):
    from app.db import init_db

    init_db()
    for name in SETTINGS:
        monkeypatch.setenv(name, "  ")
    monkeypatch.setenv("AI_API_KEY", " sk-SECRET\n")
    provider.answers(openai())
    screen()
    sent = provider.calls[0]
    assert str(sent.url) == "https://api.openai.com/v1/moderations"
    assert sent.headers["authorization"] == "Bearer sk-SECRET"
    assert json.loads(sent.content)["model"] == "omni-moderation-latest"
    monkeypatch.setenv("AI_PROVIDER", "0g")
    provider.answers(chat())
    screen()
    assert json.loads(provider.calls[0].content)["max_tokens"] == 2000


def test_a_0g_key_is_never_sent_to_openai(zero_g, monkeypatch):
    monkeypatch.setenv("MODERATION_PROVIDER", "openai")
    zero_g.answers(openai())
    refused()
    assert not zero_g.calls and "reason=not_set code=MODERATION_API_KEY" in zero_g.log()
    monkeypatch.setenv("MODERATION_API_KEY", "sk-openai")
    screen()
    assert zero_g.calls[0].headers["authorization"] == "Bearer sk-openai"


@pytest.mark.parametrize("zero", [False, True])
@pytest.mark.parametrize("reply, reason", [
    (error(401, "invalid_api_key"), "reason=http_401 code=invalid_api_key"),
    (error(404, "model_not_found"), "reason=http_404 code=model_not_found"),
    (httpx.Response(302, json={"results": [{"flagged": False}], "choices": [{"message": {"content": CLEAN}, "finish_reason": "stop"}]}), "reason=http_302"),
    (error(403, "sk-SECRET"), "reason=http_403 code=-"),
    (error(403, TEXT), "reason=http_403 code=-"),
    (httpx.Response(403, text="<html>sk-SECRET " + TEXT), "reason=http_403 code=-"),
    (httpx.ConnectTimeout("sk-SECRET"), "reason=ConnectTimeout"),
    (httpx.Response(200, text="sk-SECRET " + TEXT), "reason=unreadable_answer"),
])
def test_the_log_names_the_reason_and_never_the_text_or_the_key(provider, monkeypatch, zero, reply, reason):
    if zero:
        monkeypatch.setenv("AI_PROVIDER", "0g")
    provider.answers(reply)
    refused()
    line = provider.log()
    assert "ai_failure feature=moderation" in line and reason in line
    assert ("host=router-api.0g.ai" if zero else "host=api.openai.com") in line
    assert "SECRET" not in line and "travel" not in line


def test_a_missing_model_and_a_cut_off_answer_are_named(zero_g, monkeypatch):
    zero_g.answers(chat("", "length"))
    refused()
    assert "reason=unusable_answer code=length" in zero_g.log()
    monkeypatch.setenv("AI_MODEL", "")
    refused()
    assert "reason=not_set code=AI_MODEL" in zero_g.log()


def test_next_can_be_pressed_again_after_a_failure_halfway(provider, client, login, monkeypatch):
    """What the phone app does on "What may I mention?": permissions first, then one fact at a time."""
    import app.main as main

    monkeypatch.setattr(main, "moderate", ai.moderate)
    login("maya")
    before = {m["id"] for m in client.get("/api/memories").json()}
    facts = [
        {"category": "values", "content": f"My answer to question {i} is yes.", "visibility": "shareable", "question_id": f"q{i}_x"}
        for i in range(4)
    ]

    def press_next():
        assert client.put("/api/privacy/permissions", json={"grants": {"allow_shareable_facts": True}}).status_code == 200
        for fact in facts:
            r = client.post("/api/memories", json=fact)
            if r.status_code != 200:
                return r
        return None

    def saved():
        return [m for m in client.get("/api/memories").json() if m["id"] not in before]

    provider.answers(openai(), openai(), error(401))
    failed = press_next()
    assert failed.status_code == 503 and "Safety screening is unavailable" in failed.json()["detail"]
    assert len(saved()) == 2  # only what passed screening
    provider.answers(openai())
    assert press_next() is None
    assert press_next() is None
    rows = saved()
    assert len(rows) == 4 and {m["content"] for m in rows} == {f["content"] for f in facts}
    assert all(m["version"] == 1 and m["visibility"] == "shareable" for m in rows)
