"""Dates overlap when the model speaks, and a long one never stops the heartbeat."""

import asyncio

import pytest

import app.alerts as alerts
import app.worker as worker


class Stop(Exception):
    pass


def drive(monkeypatch, slots, dates, seconds=0.05, beat_every=0.0):
    """Run the real loop over stand-in dates. Returns the most that ran at once and the heartbeats during them."""
    state = {"left": dates, "now": 0, "most": 0, "done": 0, "beats": 0}

    async def one():
        if not state["left"]:
            if state["done"] == dates:
                raise Stop
            return False
        state["left"] -= 1
        state["now"] += 1
        state["most"] = max(state["most"], state["now"])
        await asyncio.sleep(seconds)
        state["now"] -= 1
        state["done"] += 1
        return True

    async def nothing():
        return False

    def beat(**stats):
        state["beats"] += bool(state["now"])

    monkeypatch.setenv("WORKER_DATES", str(slots))
    monkeypatch.setattr(worker, "process_one", one)
    monkeypatch.setattr(worker, "process_outbox", nothing)
    monkeypatch.setattr(alerts, "BEAT_EVERY", beat_every)
    monkeypatch.setattr(alerts, "beat", beat)
    monkeypatch.setattr(alerts, "alert", lambda *a, **k: None)
    with pytest.raises(Stop):
        asyncio.run(worker.loop())
    return state


def test_dates_overlap_up_to_the_limit(client, monkeypatch):
    state = drive(monkeypatch, slots=3, dates=8)
    assert (state["most"], state["done"]) == (3, 8)


def test_one_slot_runs_them_one_at_a_time(client, monkeypatch):
    state = drive(monkeypatch, slots=1, dates=3)
    assert (state["most"], state["done"]) == (1, 3)


def test_the_heartbeat_goes_on_during_a_long_date(client, monkeypatch):
    # Before, the loop waited for the date: past three minutes the site called a healthy worker late.
    assert drive(monkeypatch, slots=1, dates=1, seconds=2.5)["beats"] >= 2


@pytest.mark.parametrize("value,minds,wanted", [("", False, 4), ("", True, 1), ("2", True, 1), ("99", False, 16), ("0", False, 1), ("lots", False, 4)])
def test_the_limit(monkeypatch, value, minds, wanted):
    monkeypatch.setenv("WORKER_DATES", value)
    monkeypatch.setattr(worker, "minds_enabled", lambda: minds)
    assert worker.date_slots() == wanted
