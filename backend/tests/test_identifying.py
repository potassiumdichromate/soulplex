"""Before both people choose to share, neither twin may say who its person is: no contact details, social handles,
real name or workplace, on a date spoken by the model or by Hello Minds."""

import pytest

import app.minds as minds
from app.about import facts as about_facts
from app.ai import contains_contact, identifying, role, workplace
from app.db import uid
from test_audit import run, two_minds  # noqa: F401  (two_minds is a fixture)
from test_minds import fake  # noqa: F401  (a fixture)

MAYA = {"real_name": "Maya Rao", "about": {"job": "a product designer at Northwind Labs"}}


@pytest.mark.parametrize("text", [
    "find me @maya.rao", "insta: maya_rao", "my telegram is @mr_22", "Snapchat - mayarao", "ig:mayarao",
    "write to maya@example.com", "+971 50 123 4567", "https://example.com/me", "WhatsApp: 0501234567",
])
def test_contact_details_and_handles_are_caught(text):
    assert contains_contact(text)


@pytest.mark.parametrize("text", [
    "I love Instagram photos of old cafés.", "Instagram is fun but I prefer film.", "We met at 7 for coffee.",
    "Telegram me your thoughts? No, let's just talk here.", "I scored 4 out of 5.",
])
def test_ordinary_talk_is_not(text):
    assert not contains_contact(text)


def test_a_twin_learns_the_work_but_not_the_workplace():
    assert role("a product designer at Northwind Labs") == "a product designer"
    assert workplace("nurse @ City Hospital") == "City Hospital"
    assert role("an engineer for Acme") == "an engineer" and role("a teacher") == "a teacher"
    said = [f for f in about_facts({"job": "a product designer at Northwind Labs"}) if f[0] == "job"]
    assert said and "Northwind" not in said[0][2] and "product designer" in said[0][2]


@pytest.mark.parametrize("line, caught", [
    ("I'm Maya, by the way.", True),
    ("Maya Rao would love this place.", True),
    ("Most days I'm at Northwind Labs until six.", True),
    ("I work at northwind labs, you know.", True),
    ("Maya loves slow mornings.", False),  # a first word alone could be any word: the model never knows the name
    ("I design things people use every day.", False),
])
def test_a_line_that_names_its_person_is_caught(line, caught):
    assert identifying(line, MAYA) is caught


def test_a_mind_that_names_a_workplace_says_it_again(two_minds, monkeypatch):
    asked, lines = [], iter(["Honestly I'm at Northwind Labs most evenings.", "I love slow mornings."])

    async def say(alias, mind_id, text, timeout):
        asked.append(text)
        return next(lines)

    monkeypatch.setattr(minds, "say", say)
    actor = {"id": uid(), "name": "Blue Cedar", "mind_id": "m", "facts": [], **MAYA}
    spec = {"name": "Coffee", "blurb": ""}
    assert run(minds.date_line(uid(), actor, "Green Fern", spec, {"title": "t"}, [], 1)) == "I love slow mornings."
    assert len(asked) == 2 and "workplace" in asked[0] and "Northwind" not in asked[1]
