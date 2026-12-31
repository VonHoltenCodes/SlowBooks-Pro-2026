# ============================================================================
# One at a time (2.34.3, #1956).
#
# An action that may happen once to a record (void it, process it, approve
# it, post it) is refused a second time by a check the route makes: "already
# voided", "already processed". Two requests for the same action at the same
# moment could both make that check before either had saved, and both go on:
# a journal entry reversed twice, a pay run posted twice.
#
# So the second of two such requests now waits for the first, here, before
# its route reads anything, and then reads what the first one left:
#
#   SQLite        the write lock is taken at the start (BEGIN IMMEDIATE, as
#                 a row lock does there; see app/database.py). The second
#                 waits on it, up to the connection's busy_timeout.
#   PostgreSQL    a transaction-scoped advisory lock named for the request's
#                 path, which is the action and the record. It is let go at
#                 the commit or the rollback. Requests for other records,
#                 and other actions, do not wait on it.
#
# It adds no check of its own: what refuses the second request is the
# route's own, now made after the first has finished. The routes that
# already lock their row keep doing so; that covers two different actions on
# one record, which this does not.
#
# get_db calls for_request() for every request; the words below decide
# which ones it applies to.
# ============================================================================

import hashlib

from sqlalchemy import text

# The last word of a request such as POST /api/bills/12/void. An action
# on one record that a route refuses, or should refuse, to repeat. A new
# action of that kind is added here; tests/test_one_at_a_time.py holds the
# voids, the posts, the approvals and the pay run's Process to it.
ACTIONS = frozenset(
    {
        "accept",
        "accrue",
        "add",
        "add-all",
        "adjust",
        "apply",
        "approve",
        "auto-match",
        "bill",
        "billing",
        "cancel",
        "cleared",
        "close",
        "complete",
        "convert",
        "convert-to-bill",
        "copy-forward",
        "decision",
        "delete",
        "deposits",
        "discount",
        "dispose",
        "earnest-money",
        "end",
        "enter",
        "exclude",
        "exclude-all",
        "funds",
        "generate",
        "hold",
        "invoice",
        "lost",
        "mark-all",
        "mark-verified",
        "match",
        "own-funds",
        "pause",
        "pay-bills",
        "payout",
        "post",
        "post-legacy-balance",
        "post-purchase",
        "post-to-job",
        "process",
        "promote",
        "receive-payment",
        "refund",
        "reject",
        "release-hold",
        "release-retainage",
        "reopen",
        "restore",
        "resume",
        "return",
        "revalue",
        "revise",
        "sign",
        "start-over",
        "sub-order",
        "submit",
        "trust",
        "unmatch",
        "void",
        "withdraw",
        "write-off",
    }
)


def key_for(method: str | None, path: str | None) -> str | None:
    """The name two requests share when they ask for the same action on the
    same record: the request's own path, such as /api/bills/12/void. None
    for every other request (a read, a save, an action on no one record,
    an action not in ACTIONS)."""
    if (method or "").upper() != "POST" or not path:
        return None
    path = path.rstrip("/")
    *before, action = path.split("/")
    if action not in ACTIONS or not any(part.isdigit() for part in before):
        return None
    return path


def hold(db, key: str) -> None:
    """Wait for any other request holding KEY to finish, and hold it until
    this session commits or rolls back."""
    from app.database import begin_write

    dialect = getattr(getattr(db.get_bind(), "dialect", None), "name", "")
    if dialect == "sqlite":
        begin_write(db)
    elif dialect == "postgresql":
        number = int.from_bytes(
            hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest(),
            "big",
            signed=True,
        )
        db.execute(text("SELECT pg_advisory_xact_lock(:n)"), {"n": number})


def for_request(db, request) -> None:
    """get_db's call: hold the request's key, when it has one."""
    scope = getattr(request, "scope", None) or {}
    key = key_for(scope.get("method"), scope.get("path"))
    if key:
        hold(db, key)
