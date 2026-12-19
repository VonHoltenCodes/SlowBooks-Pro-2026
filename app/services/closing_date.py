# ============================================================================
# Closing Date Enforcement — prevent modifications before closing date
# Feature 10: Configurable closing date with optional password override
# ============================================================================

import hmac
import logging
import threading
import time
from datetime import date
from urllib.parse import unquote

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.settings import Settings
from app.services.crypto import decrypt_value
from app.services.request_context import closing_date_password
from app.services.terminology import Sentence

logger = logging.getLogger(__name__)

# The override password travels with the one request it is meant for, in a
# header, percent-encoded (UTF-8) so any character survives. Only a signed-in
# person's request carries it through (get_db / the request middleware);
# an API token's never does — agents must not hold the override.
PASSWORD_HEADER = "X-Closing-Date-Password"
# Sent back on a refusal when an override password is set, so the page knows
# to ask for it: "password" (none given) or "wrong-password".
OVERRIDE_HEADER = "X-Closing-Date-Override"
# Session.info key get_db stamps the supplied password under.
SESSION_INFO_KEY = "closing_date_password"

_MAX_PASSWORD_LEN = 1024

# Wrong override passwords are limited, so a signed-in person can't try one
# guess after another until the lock opens: after WRONG_LIMIT wrong
# passwords within WRONG_WINDOW seconds the override is refused for
# LOCK_SECONDS, the right password included. Kept per company file, in this
# process (the desktop app and Server Edition run one); a right password
# clears the count.
WRONG_LIMIT = 5
WRONG_WINDOW = 600
LOCK_SECONDS = 600
_wrong: dict[str, list[float]] = {}
_locked_until: dict[str, float] = {}
_guard = threading.Lock()


def _company_key(db: Session) -> str:
    try:
        return str(db.get_bind().url)
    except Exception:
        return "default"


def _lock_remaining(key: str, now: float) -> float:
    with _guard:
        until = _locked_until.get(key, 0.0)
        if until <= now:
            _locked_until.pop(key, None)
            return 0.0
        return until - now


def _note_wrong(key: str, now: float) -> float:
    """Count a wrong password. The seconds the override is now locked for:
    LOCK_SECONDS when this one reached the limit, else 0."""
    with _guard:
        recent = [t for t in _wrong.get(key, []) if now - t < WRONG_WINDOW]
        recent.append(now)
        locked = 0.0
        if len(recent) >= WRONG_LIMIT:
            _locked_until[key] = now + LOCK_SECONDS
            recent = []
            locked = float(LOCK_SECONDS)
        _wrong[key] = recent
        return locked


def _locked_refusal(detail: str, remaining: float) -> HTTPException:
    minutes = max(1, int(-(-remaining // 60)))
    return HTTPException(
        status_code=403,
        # joined with +, so a Sentence's data stays data (check_closing_date)
        detail=detail
        + (
            " Too many wrong closing-date passwords were entered; "
            f"try again in {minutes} minute{'' if minutes == 1 else 's'}."
        ),
        headers={OVERRIDE_HEADER: "locked"},
    )


def _clear_wrong(key: str) -> None:
    with _guard:
        _wrong.pop(key, None)
        _locked_until.pop(key, None)


def reset_override_attempts() -> None:
    """Forget every count and lock (tests; a restart does the same)."""
    with _guard:
        _wrong.clear()
        _locked_until.clear()


def password_from_header(raw: str | None) -> str | None:
    """The password a request carried in PASSWORD_HEADER, decoded."""
    if not raw or len(raw) > 3 * _MAX_PASSWORD_LEN:
        return None
    value = unquote(raw)
    return value if 0 < len(value) <= _MAX_PASSWORD_LEN else None


def get_closing_date(db: Session) -> date | None:
    """Get the configured closing date, or None if not set."""
    row = db.query(Settings).filter(Settings.key == "closing_date").first()
    if row and row.value:
        try:
            return date.fromisoformat(row.value)
        except ValueError:
            return None
    return None


def _supplied_password(db: Session) -> str | None:
    """The override password sent with the current request, if any: stamped
    on the Session by get_db (the path that holds on every runtime), or the
    request contextvar for a session opened outside get_db."""
    info = getattr(db, "info", None)
    if isinstance(info, dict) and info.get(SESSION_INFO_KEY):
        return info[SESSION_INFO_KEY]
    return closing_date_password.get()


# With a closing date and no closing-date password, a company may choose to
# warn and let the change be saved (#1277): closing_date_no_password = "warn"
# (Settings → Closing Date → Without a password). The refusal then carries
# OVERRIDE_HEADER "confirm", the page asks, and sends the change again with
# CONFIRM_VALUE in PASSWORD_HEADER — the override's own path, so a
# signed-in person only, never an API token. It is recorded as an override
# with its own audit source (WARNED_SOURCE), so the Closing Date Exceptions
# report tells a warned save from a password. "refuse", the default, keeps
# the refusal. A password, when set, is asked for either way — and a stored
# password that can no longer be read is still a password: it refuses,
# never warns.
NO_PASSWORD_KEY = "closing_date_no_password"
CONFIRM_VALUE = "confirm"
# The audit source of an override made with the password, and of one made
# by confirming the warning: the OVERRIDE row and every row the request
# changes after it carry it (audit._after_flush).
OVERRIDE_SOURCE = "closing_date_override"
WARNED_SOURCE = "closing_date_warned"
# What the Session.info flag holds for a warned save (True for a password).
_WARNED_FLAG = "warned"
# The warn-mode refusal's own sentence, after the date.
WARN_REFUSAL = (
    "The change was not saved: a change in a closed period is saved only "
    "when a signed-in person confirms it in SlowBooks Pro."
)


def _no_password_mode(db: Session) -> str:
    row = db.query(Settings).filter(Settings.key == NO_PASSWORD_KEY).first()
    value = (row.value if row and row.value else "refuse").strip().lower()
    return "warn" if value == "warn" else "refuse"


def password_is_set(db: Session) -> bool:
    """Whether a closing-date password is stored — readable or not. One that
    can no longer be decrypted (the settings key changed) still counts: the
    period it guards is never opened to a warned save."""
    row = db.query(Settings).filter(Settings.key == "closing_date_password").first()
    return bool(row and row.value)


def locked_for_good(db: Session) -> bool:
    """A change in the closed period can't be made at all: no password to
    give, and the company refuses rather than warns."""
    return not password_is_set(db) and _no_password_mode(db) == "refuse"


def override_source(session) -> str | None:
    """The audit source for rows a request writes after its closing-date
    override was recorded, or None when it used none."""
    info = getattr(session, "info", None)
    if not isinstance(info, dict):
        return None
    flag = info.get("_closing_override_recorded")
    if not flag:
        return None
    return WARNED_SOURCE if flag == _WARNED_FLAG else OVERRIDE_SOURCE


def check_closing_date(
    db: Session, txn_date: date, password: str = None, document: str | None = None
):
    """Raise HTTPException if txn_date is on or before the closing date.
    If a closing_date_password is set and the caller provides it (as the
    argument, or as the signed-in person's PASSWORD_HEADER on this request),
    allow the change and record that the lock was overridden.

    `document` names what is being changed ("Invoice 1011"); given, the
    refusal names it and its date, as the check batch's does (W-149). A
    Sentence (said()) keeps its data as it is through the error body's
    vocabulary swap: a nonprofit's program-fee "Invoice 1011" is no pledge."""
    closing = get_closing_date(db)
    if closing is None:
        return  # No closing date configured

    if txn_date <= closing:
        pw_row = (
            db.query(Settings).filter(Settings.key == "closing_date_password").first()
        )
        stored = ""
        pw_has_value = bool(pw_row and pw_row.value)
        if pw_has_value:
            try:
                stored = decrypt_value(pw_row.value)
            except Exception:
                # Unreadable (the settings key changed): no override is
                # possible, and the refusal must still be a refusal, not a 500.
                stored = ""
        if password is None:
            password = _supplied_password(db)
        if document:
            dated = (
                f" is dated {txn_date}, on or before the closing date "
                f"({closing}). Modifications to closed periods are not allowed."
            )
            # a Sentence joins on with + so its data stays data; plain text
            # reads as it always has
            detail = (
                document + dated
                if isinstance(document, Sentence)
                else f"{document}{dated}"
            )
        else:
            detail = (
                f"Transaction date {txn_date} is on or before the closing date "
                f"({closing}). Modifications to closed periods are not allowed."
            )
        key = _company_key(db)
        now = time.monotonic()
        if stored:
            # While locked, say so at once, even to a request that brought no
            # password: asking for one the lock would refuse anyway was one
            # more step to the same refusal (skytech N3).
            remaining = _lock_remaining(key, now)
            if remaining:
                raise _locked_refusal(detail, remaining)
        # compare bytes: compare_digest refuses a str with non-ASCII characters
        if (
            stored
            and password
            and hmac.compare_digest(password.encode("utf-8"), stored.encode("utf-8"))
        ):
            _clear_wrong(key)
            _record_override(db, closing, txn_date)
            return  # Password override accepted
        # a stored password, even one that can't be read, never warns
        if not pw_has_value and _no_password_mode(db) == "warn":
            if password == CONFIRM_VALUE:
                _record_override(db, closing, txn_date, warned=True)
                return  # warned, and the person chose to go ahead
            # Read by a person (the page asks "Save the change anyway?" after
            # it) and by an API token or AI assistant, which can never
            # confirm: it must read as a refusal.
            raise HTTPException(
                status_code=403,
                detail=(
                    f"{document} is dated {txn_date}, on or before the closing "
                    f"date ({closing}). {WARN_REFUSAL}"
                    if document
                    else f"The date {txn_date} is on or before the closing date "
                    f"({closing}). {WARN_REFUSAL}"
                ),
                headers={OVERRIDE_HEADER: "confirm"},
            )
        headers = None
        if stored:
            if password:
                locked = _note_wrong(key, now)
                # Never log or echo the value, only that it did not match.
                logger.warning("closing-date override refused: wrong password")
                detail += " The closing-date password you entered is not correct."
                if locked:
                    # This answer is the one that locked it: say so now, not
                    # on the next try.
                    raise _locked_refusal(detail, locked)
                headers = {OVERRIDE_HEADER: "wrong-password"}
            else:
                detail += " Enter the closing-date password to make this change."
                headers = {OVERRIDE_HEADER: "password"}
        raise HTTPException(status_code=403, detail=detail, headers=headers)


def _record_override(
    db: Session, closing: date, txn_date: date, warned: bool = False
) -> None:
    """One audit row per request that used the override (the rows it
    changed are audited as usual), written in the request's own transaction
    so a change that fails leaves no claim that it happened. `warned`: the
    person confirmed the warning (no password is set) rather than giving
    the password; the row and the rows after it carry WARNED_SOURCE."""
    info = getattr(db, "info", None)
    if isinstance(info, dict):
        if info.get("_closing_override_recorded"):
            return
        info["_closing_override_recorded"] = _WARNED_FLAG if warned else True
    logger.info(
        "closing-date %s: a %s change inside a period closed through %s",
        "warning confirmed" if warned else "override used",
        txn_date,
        closing,
    )
    try:
        from app.services.audit import log_event

        log_event(
            db,
            table_name="closing_date",
            record_id=0,
            action="OVERRIDE",
            new_values={
                "closing_date": closing.isoformat(),
                "transaction_date": txn_date.isoformat(),
            },
            source=WARNED_SOURCE if warned else OVERRIDE_SOURCE,
        )
    except Exception:
        logger.exception("could not record the closing-date override")
