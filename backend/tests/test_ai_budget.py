"""Soulplex's daily AI allowance is one count in the database, shared by the API and the worker. Every call reserves
its most it could cost first, so no two processes can both spend the last of it, and production can't run without it."""

import asyncio
import threading

import httpx
import pytest

from app import ai, usage


def test_reservations_never_go_over_even_when_they_race(client, monkeypatch):
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "1000")
    won, start = [], threading.Barrier(20)

    def take():
        start.wait()
        won.append(usage.reserve(100))

    threads = [threading.Thread(target=take) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(1 for r in won if r) == 10
    assert usage.spent_today() == 1000 and usage.over_allowance()


def test_what_a_call_really_used_replaces_its_reservation(client, monkeypatch):
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "1000")
    held = usage.reserve(600)
    assert held and not usage.reserve(500)
    usage.settle(held, 150)
    assert usage.spent_today() == 150 and usage.reserve(500)
    usage.settle(held, 999)  # settled once only
    assert usage.spent_today() == 650
    refused = usage.reserve(100)
    usage.settle(refused, 0)  # refused before any work: given back
    assert usage.spent_today() == 650


def answer(total_tokens=None):
    usage_part = {} if total_tokens is None else {"usage": {"total_tokens": total_tokens}}
    return httpx.Response(200, json={"choices": [{"message": {"content": '{"text": "Hi", "fact_ids": []}'}, "finish_reason": "stop"}], **usage_part})


def model_answers(monkeypatch, response):
    async def post(client, url, **kwargs):
        return response

    monkeypatch.setattr(ai, "_post", post)


def test_a_model_call_is_counted_by_what_it_really_used(client, monkeypatch):
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "100000")
    model_answers(monkeypatch, answer(321))
    asyncio.run(ai.structured("system", {"x": 1}, ai.Turn, feature="date_line"))
    assert usage.spent_today() == 321
    # An answer that doesn't say what it used keeps its whole reservation.
    model_answers(monkeypatch, answer())
    asyncio.run(ai.structured("system", {"x": 1}, ai.Turn, feature="date_line"))
    assert usage.spent_today() > 321 + 800
    # A refused request is given back.
    before = usage.spent_today()
    model_answers(monkeypatch, httpx.Response(500, json={}))
    with pytest.raises(ai.ProviderError):
        asyncio.run(ai.structured("system", {"x": 1}, ai.Turn, feature="date_line"))
    assert usage.spent_today() == before


def test_a_call_that_would_go_over_is_never_made(client, monkeypatch):
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", "500")  # less than any call could cost
    made = []

    async def post(client, url, **kwargs):
        made.append(url)
        return answer(10)

    monkeypatch.setattr(ai, "_post", post)
    with pytest.raises(ai.OverAllowance):
        asyncio.run(ai.structured("system", {}, ai.Turn, feature="moderation"))
    assert not made


def test_if_the_allowance_cant_be_read_nothing_is_called(client, monkeypatch):
    def broken(tokens):
        raise RuntimeError("database away")

    monkeypatch.setattr(usage, "reserve", broken)
    with pytest.raises(ai.ProviderError):
        asyncio.run(ai.structured("system", {}, ai.Turn, feature="moderation"))


@pytest.mark.parametrize("value", ["0", "-5", "lots", "2000000000"])
def test_production_needs_a_real_limit(monkeypatch, value):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", value)
    with pytest.raises(RuntimeError):
        usage.require_limit()
    assert usage.daily_limit() == usage.DEFAULT_DAILY_TOKENS  # never unlimited, whatever is set


def test_production_starts_with_a_limit_or_the_default(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    for value, limit in (("", usage.DEFAULT_DAILY_TOKENS), ("50000", 50000)):
        monkeypatch.setenv("AI_DAILY_TOKEN_LIMIT", value)
        usage.require_limit()
        assert usage.daily_limit() == limit
