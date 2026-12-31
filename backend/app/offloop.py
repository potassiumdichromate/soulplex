"""Handlers that wait for a model run away from the main event loop, so that loop never waits for the database.

A plain `def` endpoint runs in a thread and can hold a row until the main loop finishes its request. An `async def`
endpoint used to run its queries on the main loop itself. When one of those needed a row that a thread's unfinished
request still held, the loop waited for the row, the row waited for the loop, and the whole site stood still until a
restart. With 40 simulated members that happened within three minutes.

@with_password is the same for sign-in and registration, with places of its own. Checking a password is slow on purpose
and a crowd signing in has to queue for it. That queue must not hold up someone sending a chat message.

@off_main_loop gives each request its own thread and loop, a limited number at a time. @on_minds_loop is for handlers
that may talk to Hello Minds: its connections and call limits belong to one loop, so those requests share one.
Every `async def` route must carry one of them; tests/test_offloop.py checks.
"""

import asyncio
import functools
import threading

import anyio
import anyio.to_thread
from fastapi import Request

from .db import aside

AT_ONCE = 20  # apart from the 40 threads plain endpoints use, so slow model answers can't take those
_lock = threading.Lock()
_loop = None
_limits = {}


def _minds_loop():
    global _loop

    def forever(loop):
        aside.on = True
        loop.run_forever()

    with _lock:
        if _loop is None or _loop.is_closed():
            _loop = asyncio.new_event_loop()
            threading.Thread(target=forever, args=(_loop,), name="minds-handlers", daemon=True).start()
        return _loop


async def _body_first(values):
    for value in values:
        if isinstance(value, Request):
            await value.body()  # read here, where the connection lives; the handler then finds it ready


def _limit(queue):
    loop = asyncio.get_running_loop()
    if loop not in _limits:
        _limits.clear()  # tests start many loops, a server has one
        _limits[loop] = {}
    return _limits[loop].setdefault(queue, anyio.CapacityLimiter(AT_ONCE))


def off_main_loop(handler, queue="work"):
    @functools.wraps(handler)
    async def run(*args, **kwargs):
        await _body_first((*args, *kwargs.values()))

        def alone():
            aside.on = True
            try:
                return asyncio.run(handler(*args, **kwargs))
            finally:
                aside.on = False

        return await anyio.to_thread.run_sync(alone, limiter=_limit(queue))

    run.off_main_loop = True
    return run


def with_password(handler):
    return off_main_loop(handler, "passwords")


def on_minds_loop(handler):
    @functools.wraps(handler)
    async def run(*args, **kwargs):
        await _body_first((*args, *kwargs.values()))
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(handler(*args, **kwargs), _minds_loop()))

    run.off_main_loop = True
    return run


async def close_minds_loop(work):
    """Run a coroutine function there, if that loop was ever needed (closing its connections on shutdown)."""
    if _loop is not None and not _loop.is_closed():
        await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(work(), _loop))
