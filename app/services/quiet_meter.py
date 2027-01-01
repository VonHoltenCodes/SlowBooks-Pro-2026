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
# ============================================================================

from __future__ import annotations

import time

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
