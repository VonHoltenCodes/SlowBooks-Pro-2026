# ============================================================================
# The quiet meter (#1991): is anyone using this server right now?
#
# A Server Edition host that updates itself overnight waits for a quiet
# server: no request in flight, and no signed-in request for fifteen
# minutes. This module is the two numbers that answer it.
#
# It is on every request's path, so it is as small as it can be: entering
# and leaving a request is one addition and one subtraction on an integer,
# made on the server's own event loop (one thread, so no lock), and a
# signed-in request adds one read of the monotonic clock. Nothing is
# allocated, logged or written. The thread that asks reads the two numbers
# as they are; a read that is a moment old is what it needs.
#
# What is not activity: the liveness check, the update check and the
# update's own status, which a browser left open (or this server's own
# update) asks for without anyone being there. A page left open on Bank
# Accounts refreshes the Mercury balances every fifteen seconds, and is not
# someone working either.
#
# What is activity without a sign-in's request: an employee in the portal,
# a customer on the pay page, a print sheet being drawn (touch_public), and
# someone typing in a form, which sends nothing by itself: the page says so
# with GET /api/system/activity, at most every five minutes, while there is
# keyboard or pointer input.
#
# The server's own background work (the day's schedules, the hourly and
# weekly checks) is in flight while it runs (working), entered and left on
# the event loop like a request, so the count still needs no lock.
# ============================================================================

from __future__ import annotations

import time
from contextlib import contextmanager

# Requests that are nobody working: never counted as in flight, and never
# as a signed-in person's activity.
NOT_WORK = frozenset(
    {
        "/health",
        "/api/system",
        "/api/system/update-check",
        "/api/system/app-update/status",
        "/api/system/auto-update",
        "/api/mercury/status",
    }
)

_in_flight = 0
_last_activity: float | None = None
_started = time.monotonic()


def counts(path: str) -> bool:
    """Whether a request for ``path`` is work at all."""
    return path not in NOT_WORK


def enter() -> None:
    global _in_flight
    _in_flight += 1


def leave() -> None:
    global _in_flight
    _in_flight -= 1


def touch(method: str, path: str, token: bool) -> None:
    """An authenticated request passed the gate. A person's request to the
    app's own interface is activity, whatever it asks; an API token's is
    activity when it changes something (a program that only reads, every
    minute, all night, is not someone working)."""
    global _last_activity
    if path in NOT_WORK or not path.startswith("/api/"):
        return
    if token and method in ("GET", "HEAD", "OPTIONS"):
        return
    _last_activity = time.monotonic()


# Requests that pass the gate with no sign-in and are still a person using
# this server: the employee portal, the customer's pay page, a print sheet.
PUBLIC_WORK = ("/portal/", "/pay/", "/print/")
# the pay page's own button (the provider's webhook beside it is a program)
PUBLIC_WORK_END = "/create-checkout-session"


def touch_public(path: str) -> None:
    """A request the gate let through with no sign-in. Most are nobody
    working (the page's own files, the sign-in screen, a webhook); those
    under PUBLIC_WORK are."""
    global _last_activity
    if path.startswith(PUBLIC_WORK) or (
        path.startswith("/api/payments/") and path.endswith(PUBLIC_WORK_END)
    ):
        _last_activity = time.monotonic()


@contextmanager
def working():
    """The server's own background work, in flight for as long as it runs:
    a server that is entering the day's schedules is not quiet. Entered and
    left on the event loop, around the wait for the work, never from the
    thread that does it."""
    enter()
    try:
        yield
    finally:
        leave()


def in_flight() -> int:
    return _in_flight


def seconds_since_activity(now: float | None = None) -> float:
    """Seconds since the last activity, or since the server started when
    there has been none: a server that has just started is not yet known
    to be quiet."""
    now = time.monotonic() if now is None else now
    since = _started if _last_activity is None else _last_activity
    return max(0.0, now - since)


def reset(started: float | None = None) -> None:
    """Tests: a meter as it is when the server starts."""
    global _in_flight, _last_activity, _started
    _in_flight = 0
    _last_activity = None
    _started = time.monotonic() if started is None else started
