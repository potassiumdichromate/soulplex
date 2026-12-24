"""What a twin says about a person must be something that person approved. Code decides, not the checking model."""

import asyncio
import json

import httpx
import pytest

import app.ai as ai
import app.claims as claims
import app.rehearse as rehearse
import app.resonance as resonance
from app import usage

CHECK, SUPPORTED = claims.check, claims.supported  # the shared fixture swaps them
FACTS = [{"id": "f1", "content": "I bake on Sundays.", "category": "lifestyle"}]
A = {"id": "a", "name": "Pearl Cove", "facts": FACTS}
B = {"id": "b", "name": "Olive Reed", "facts": []}


def claim(words, about="self", source="none"):
    return claims.Claim(words=words, about=about, source=source)


@pytest.mark.parametrize("found,earlier,bad,used", [
    ([claim("I bake", source="f1")], [], [], ["f1"]),
    ([claim("I bake with my sister")], [], ["I bake with my sister"], []),
    ([claim("I bake", source="f9")], [], ["I bake"], []),  # an id that isn't theirs
    ([claim("I bake", source="conversation")], ["x"], ["I bake"], []),  # the other twin saying it proves nothing
    ([claim("you like the sea", "other", "conversation")], ["x"], [], []),
    ([claim("you like the sea", "other", "conversation")], [], ["you like the sea"], []),  # nothing was said yet
    ([claim("you like the sea", "other", "f1")], ["x"], ["you like the sea"], []),
    ([claim("we both bake", "both", "f1")], ["x"], ["we both bake"], []),
    ([claim("?", "someone", "f1")], ["x"], ["?"], []),
])
def test_code_decides(found, earlier, bad, used):
    assert claims.judge(found, FACTS, earlier) == (bad, used)


@pytest.fixture()
def model(monkeypatch):
    for key, value in {"AI_PROVIDER": "0g", "AI_API_KEY": "sk-x", "AI_MODEL": "m"}.items():
        monkeypatch.setenv(key, value)
    for key in ("MODERATION_PROVIDER", "MODERATION_API_KEY", "MODERATION_LLM_MODEL", "CLAIM_CHECK_MODEL", "AI_BASE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(ai, "_wait", lambda r: 0)
    monkeypatch.setattr(claims, "check", CHECK)
    monkeypatch.setattr(claims, "supported", SUPPORTED)
    seen = []

    def use(write=None, check=None, recap=None):
        def handle(request):
            body = json.loads(request.content)
            payload = json.loads(body["messages"][1]["content"])
            if "turn" in payload:
                kind = "line"
                answer = write(payload, sum(k == "line" and p["turn"] == payload["turn"] for k, p, _ in seen)) if write else {
                    "text": f"I bake on Sundays, take {payload['turn']}.", "fact_ids": [f["id"] for f in payload["your_facts"][:1]]}
            elif "line_to_check" in payload:
                kind, answer = "check", check(payload) if check else {"claims": []}
            elif "statements" in payload:
                kind, answer = "recap", recap(payload)
            elif "person_a" in payload:
                kind, answer = "assess", RECAP
            else:
                kind, answer = "screen", {"flagged": False, "categories": []}
            seen.append((kind, payload, body))
            if isinstance(answer, httpx.Response):
                return answer
            usage_ = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
            return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}], "usage": usage_})

        monkeypatch.setattr(ai, "transport", httpx.MockTransport(handle))

    use.seen = seen
    return use


RECAP = {
    "dimensions": [{"name": "values", "score": 80, "note": "Both value honesty."}, {"name": "lifestyle", "score": 70, "note": "She bakes."}],
    "shared": ["Baking", "A shared love of horses"], "explore": ["What Sundays look like"],
    "for_a": {"learned_about_partner": ["They have a dog"], "noticed_about_you": ["You mentioned baking"], "growth": "You seem lonely."},
    "for_b": {"learned_about_partner": ["They bake on Sundays"], "noticed_about_you": [], "growth": ""},
}


def date():
    return asyncio.run(ai.run_dialogue("cafe", A, B))[0]["dialogue"]


def test_an_invented_detail_is_refused_and_the_twin_is_told_which(model):
    invented = "I bake on Sundays with my sister in Beirut."

    def write(p, n):
        return {"text": invented if p["turn"] == 3 and n == 0 else f"I bake on Sundays, take {p['turn']}.", "fact_ids": [f["id"] for f in p["your_facts"][:1]]}

    model(write, lambda p: {"claims": [{"words": "with my sister in Beirut", "about": "self", "source": "none"}] if "Beirut" in p["line_to_check"] else []})
    assert invented not in [x["text"] for x in date()]
    asked = [b["messages"][0]["content"] for k, p, b in model.seen if k == "line" and p["turn"] == 3]
    assert len(asked) == 2 and "with my sister in Beirut" in asked[1] and "Beirut" not in asked[0]


def test_a_twin_that_keeps_inventing_stops_the_date(model):
    model(check=lambda p: {"claims": [{"words": "I bake", "about": "self", "source": "none"}]})
    with pytest.raises(ai.ProviderError, match="hasn't approved"):
        date()


@pytest.mark.parametrize("answer", [httpx.Response(500), {"nonsense": 1}])
def test_no_check_means_no_line(model, answer):
    model(check=lambda p: answer)
    with pytest.raises(ai.ProviderError):
        date()


def test_the_checker_sees_only_what_it_needs_and_can_be_another_model(model, monkeypatch):
    monkeypatch.setenv("CLAIM_CHECK_MODEL", "careful-model")
    model()
    date()
    kind, payload, body = next(x for x in model.seen if x[0] == "check")
    assert body["model"] == "careful-model"
    assert set(payload) == {"line_to_check", "speaker", "approved_facts", "earlier_lines"}
    assert payload["approved_facts"] == [{"id": "f1", "content": "I bake on Sundays."}]


def test_a_line_about_nobody_costs_nothing(model):
    model()
    assert asyncio.run(CHECK("Lovely spot, and the rain helps.", A, [])) == ([], [], 0) and not model.seen
    assert claims.worth_checking("Pearl Cove rides horses.", ("Pearl Cove",))


def test_the_recap_keeps_only_what_is_supported(model):
    fine = {"Both people brought up: Baking", "She bakes.", "What Sundays look like", "You mentioned baking", "They bake on Sundays"}
    model(recap=lambda p: {"supported": [s["number"] for s in p["statements"] if s["text"] in fine] + [99]})
    result, _ = asyncio.run(resonance.assess(A, {**B, "facts": FACTS}, [{"speaker_id": "a", "speaker": "x", "text": "I bake on Sundays.", "fact_ids": ["f1"]}]))
    text = json.dumps(result)
    assert result["method"] == "model" and "Baking" in result["shared"]
    for gone in ("horses", "dog", "lonely", "honesty"):
        assert gone not in text, gone


def test_nothing_is_called_shared_when_one_person_let_nothing_be_mentioned(model):
    model(recap=lambda p: {"supported": [s["number"] for s in p["statements"]]})  # a checker that approves everything
    result, _ = asyncio.run(resonance.assess(A, B, [{"speaker_id": "a", "speaker": "x", "text": "I bake on Sundays.", "fact_ids": ["f1"]}]))
    assert result["method"] == "model" and result["shared"] == []


def test_a_recap_that_cannot_be_checked_falls_back_to_plain_facts(model):
    model(recap=lambda p: httpx.Response(500))
    result, _ = asyncio.run(resonance.assess(A, B, [{"speaker_id": "a", "speaker": "x", "text": "I bake on Sundays.", "fact_ids": ["f1"]}]))
    assert result["method"] == "keyword-fallback" and "horses" not in json.dumps(result)


def test_the_checker_can_be_measured(model, capsys):
    good = {line for line, ok in claims.KNOWN if ok}
    model(check=lambda p: {"claims": [] if p["line_to_check"] in good else [{"words": "x", "about": "self", "source": "none"}]})
    assert claims.main() == 0 and "caught: 14 of 14" in capsys.readouterr().out
    model(check=lambda p: {"claims": []})
    assert claims.main() == 1


def test_forty_rehearsals_are_varied_measured_and_reviewable(model, tmp_path, capsys):
    pairs = [frozenset((a["name"], b["name"])) for a, b in rehearse.couples(40)]
    assert len(set(pairs)) == 40 and len({n for p in pairs for n in p}) == len(rehearse.PEOPLE)
    assert pairs == [frozenset((a["name"], b["name"])) for a, b in rehearse.couples(40)]
    with usage._lock:
        usage._pending.clear()
    model(recap=lambda p: {"supported": []},
          write=lambda p, n: {"text": f"Take {p['turn']}, my own words.", "fact_ids": [f["id"] for f in p["your_facts"]][:1]})
    assert rehearse.main(6, 2, str(tmp_path / "r"), 1.0, 2.0) == 0
    numbers = json.loads((tmp_path / "r" / "dates.json").read_text())["numbers"]
    # 8 lines, each written, screened and checked, then a recap and its check: 26 calls of 100 in and 20 out.
    assert numbers["dates_finished"] == 6 and numbers["tokens_typical"] == 26 * 120
    assert numbers["cost_usd_mean"] == pytest.approx(26 * 140 / 1e6)
    assert len((tmp_path / "r" / "lines.csv").read_text("utf-8-sig").splitlines()) == 1 + 6 * 8


def test_a_failed_rehearsal_is_counted_not_hidden(model, tmp_path):
    model(check=lambda p: {"claims": [{"words": "x", "about": "self", "source": "none"}]})
    assert rehearse.main(2, 1, str(tmp_path)) == 1
    numbers = json.loads((tmp_path / "dates.json").read_text())["numbers"]
    assert numbers["dates_failed"] == 2 and numbers["lines_refused_and_asked_again"]["evidence_check: invented"] >= 2
