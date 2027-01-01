# ============================================================================
# SlowBooks Pro — the firm profile's sign-in (#1961)
#
#   POST /api/auth/firm/login          → who you are: one password, checked
#                                        once, in the firm directory
#   POST /api/auth/firm/password       → a firm person's own new password
#   POST /api/auth/firm/company-login  → one company's own (local) user, by
#                                        that company's direct sign-in code
#
# On an install with a firm profile the sign-in asks who you are first. A
# caller who has not signed in is told no company's name, no username, no
# logo and no count; after the sign-in the person is offered the companies
# they have an active row in, and choosing or switching company
# (POST /api/auth/company, app/routes/auth.py) is decided by that row.
#
# These routes are under /api/auth/, outside the central gate, like the
# other sign-in routes: each checks the session itself. None takes an API
# token, and on an install with no firm profile each answers 404, as a
# route that is not there.
# ============================================================================

import logging
import time
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import Field

import app.database as db_module
from app.database import use_company
from app.schemas.common import StrictModel
from app.services import firm_store, firm_users, served_companies
from app.services.auth import (
    remember_this_company,
    remember_this_start,
    restore_under_way,
    sign_in_refusal,
)
from app.services.rate_limit import limiter

router = APIRouter(prefix="/api/auth/firm", tags=["firm"])
logger = logging.getLogger(__name__)

# One answer for a wrong password, a username that is not there, a sign-in
# turned off and one that is locked: nothing says which usernames exist.
SIGN_IN_REFUSAL = "Incorrect username or password"
NOT_SIGNED_IN = "Not authenticated"
TOKEN_REFUSAL = "An API token cannot reach the firm profile or its sign-in."
ONE_TIME_FIRST = (
    "Set a password of your own first: the one you signed in with was for one use."
)
LOCAL_SETUP_REFUSAL = (
    "This install has a firm profile: a firm administrator signs in and "
    "sets the company up."
)


def on() -> bool:
    """Whether this install has a firm profile."""
    return firm_store.exists()


def _firm_or_404() -> None:
    if not on():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")


def _no_token(request: Request) -> None:
    """The firm directory and its sign-in are a person's, at a sign-in
    screen: never an API token's, and so never the AI assistant's."""
    if request.headers.get("authorization"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=TOKEN_REFUSAL)


_FIRM_KEYS = (
    firm_users.SESSION_USER_KEY,
    firm_users.SESSION_VERSION_KEY,
    firm_users.SESSION_FIRM_KEY,
    firm_users.SESSION_MUST_CHANGE_KEY,
)


def _firm_part(session) -> dict:
    return {k: session[k] for k in _FIRM_KEYS if k in session}


def _served(filename: str) -> bool:
    """Whether this server can work in that company file at all."""
    if not filename:
        return False
    if filename == served_companies.started_file():
        return True
    return served_companies.enabled() and served_companies.is_served(filename)


def enter_company(request: Request, username: str, filename: str) -> bool:
    """Sign this firm person's session in to a company, if their row there
    grants it: the company belongs to the firm and has an active firm row
    of theirs. The role is the row's. False, with the session untouched,
    for a company this server does not serve, one that cannot be opened
    now, and one the person has no row in: the three are not told apart."""
    from app.routes.auth import (
        _note_sign_in,
        _record_login_attempt,
        _stash_user,
        _wait_for_the_restore,
    )

    if not _served(filename):
        return False
    session = request.session
    company = None if filename == served_companies.started_file() else filename
    try:
        with use_company(company):
            if restore_under_way():
                _wait_for_the_restore()
            db = db_module.SessionLocal()
            try:
                user = firm_users.firm_row(db, username)
                if user is None:
                    return False
                db.info["acting_username"] = user.username
                user.last_login_at = datetime.now(timezone.utc)
                db.commit()
                _record_login_attempt(db, request, success=True)
                firm = _firm_part(session)
                session.clear()
                session["authenticated"] = True
                remember_this_start(session)
                if served_companies.enabled():
                    session[served_companies.SESSION_FILE_KEY] = filename
                remember_this_company(session)
                _stash_user(request, user)
                session.update(firm)
                _note_sign_in(session, filename, user)
                return True
            finally:
                db.close()
    except served_companies.CompanyUnavailable:
        return False


def _open_first_company(request: Request, username: str, remembered) -> dict:
    """After the sign-in: straight into the company this browser was last
    in, or the only one the person has; otherwise the list to choose from.
    Only the companies this person has an active row in are ever named."""
    granted = firm_users.granted_companies(username)
    files = [c["file"] for c in granted]
    pick = remembered if remembered in files else None
    if pick is None and len(files) == 1:
        pick = files[0]
    if pick is not None and enter_company(request, username, pick):
        return {"status": "ok", "authenticated": True}
    return {"status": "ok", "authenticated": False, "companies": granted}


class FirmLogin(StrictModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=512)


@router.post("/login")
@limiter.limit("5/minute")
def firm_login(request: Request, payload: FirmLogin):
    """Sign in as one of the firm's staff: the one password, checked once in
    the firm directory, whatever number of companies the install holds.

    The tenth wrong password locks that person's sign-in for fifteen
    minutes, on top of the five a minute this route allows one address. A
    wrong password, a username that is not in the firm, a sign-in turned
    off and a locked one get the same answer, after the same one check.

    The answer says whether the session is in a company now
    (`authenticated`); when it is not, `companies` lists the ones this
    person can open (POST /api/auth/company opens one), and
    `must_change_password` says a one-time password has to be replaced
    first (POST /api/auth/firm/password)."""
    _firm_or_404()
    _no_token(request)
    found = firm_store.check_sign_in(payload.username, payload.password)
    if found is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_REFUSAL
        )
    username, record = found
    session = request.session
    remembered = session.get(served_companies.SESSION_FILE_KEY)
    # the session is made anew, as at every sign-in
    session.clear()
    session[firm_users.SESSION_USER_KEY] = username
    session[firm_users.SESSION_VERSION_KEY] = int(record.get("session_version") or 0)
    session[firm_users.SESSION_FIRM_KEY] = firm_store.firm_id()
    # the idle limit runs from here, at the list of companies too
    session["last_activity"] = int(time.time())
    if record.get("must_change_password"):
        session[firm_users.SESSION_MUST_CHANGE_KEY] = True
        return {"status": "ok", "authenticated": False, "must_change_password": True}
    return _open_first_company(request, username, remembered)


class FirmPassword(StrictModel):
    new_password: str = Field(..., min_length=1, max_length=512)
    # the password in use; not asked of a sign-in that must replace its
    # one-time password, which proved it moments ago
    current_password: Optional[str] = Field(None, max_length=512)


@router.post("/password")
@limiter.limit("5/minute")
def firm_password(request: Request, payload: FirmPassword):
    """A firm person sets their own password: replacing a one-time password
    at the first sign-in, or changing theirs with the current one to prove
    it (a wrong one counts toward the lock, as at the sign-in). Their other
    sessions end; this one goes on."""
    from app.routes.auth import _sign_out_ended, _wait_for_the_restore
    from app.services.auth import RESTORING_MESSAGE

    _firm_or_404()
    _no_token(request)
    session = request.session
    # a session already in a company is re-checked as the gate would
    refusal = sign_in_refusal(session)
    if refusal == RESTORING_MESSAGE:
        _wait_for_the_restore()
    if refusal is not None:
        _sign_out_ended(session)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=refusal)
    username = firm_users.identity(session)
    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=NOT_SIGNED_IN
        )
    if not session.get(firm_users.SESSION_MUST_CHANGE_KEY):
        if (
            not payload.current_password
            or firm_store.check_sign_in(username, payload.current_password) is None
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="The current password is not right.",
            )
    try:
        version = firm_store.set_own_password(username, payload.new_password)
    except firm_store.FirmError as exc:
        raise HTTPException(status_code=400, detail=_sentence(exc)) from None
    remembered = session.get(served_companies.SESSION_FILE_KEY)
    session[firm_users.SESSION_VERSION_KEY] = version
    session.pop(firm_users.SESSION_MUST_CHANGE_KEY, None)
    if session.get("authenticated") is True:
        return {"status": "ok", "authenticated": True}
    return _open_first_company(request, username, remembered)


# The sentences a refused change may be answered with: the store's own,
# looked up, never an exception's text on its way to a response.
def _sentence(exc: Exception) -> str:
    given = str(exc)
    known = (
        firm_store.LAST_ADMIN_MESSAGE,
        firm_store.NO_PERSON_MESSAGE,
        firm_store.NO_FIRM_MESSAGE,
        firm_store.NOT_SUPPORTED_MESSAGE,
        firm_store.DAMAGED_MESSAGE,
        "Username must be 3-50 characters: letters, digits, . _ -",
        "That username is kept for SlowBooks Pro itself. Choose another.",
        "Invalid role",
        f"Password must be at least {firm_store.MIN_PASSWORD_LEN} characters",
        "Username already exists",
        "Enter the firm's name.",
        "The firm's name must be 200 characters or fewer.",
        "This install already has a firm profile.",
    )
    for sentence in known:
        if sentence == given:
            return sentence
    return "That change could not be made."


class CompanyLogin(StrictModel):
    # the company's direct sign-in code, from the address its own users
    # were given
    link: str = Field(..., min_length=1, max_length=100)
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=512)


@router.post("/company-login")
@limiter.limit("5/minute")
def company_login(request: Request, payload: CompanyLogin):
    """Sign in as one of a company's OWN users (a client's read-only
    sign-in, say) on an install with a firm profile: by that company's
    direct sign-in code, never from a list of companies. The session is in
    that one company and cannot switch to another.

    A code that names no company, a username that is not that company's, a
    firm person's username and a wrong password get the same answer, after
    the same one password check."""
    from app.routes.auth import (
        _keep_keyring_current,
        _note_sign_in,
        _record_login_attempt,
        _stash_user,
        _user_who_may_open,
    )
    from app.services.auth import verify_password

    _firm_or_404()
    _no_token(request)
    dummy = firm_store.dummy_hash()
    target = firm_store.company_for_link(payload.link)
    session = request.session
    signed_in = False
    checked = False
    if target is not None and _served(target):
        started = target == served_companies.started_file()
        try:
            with use_company(None if started else target):
                if not restore_under_way():
                    db = db_module.SessionLocal()
                    try:
                        # the company's own users only: a firm person's row
                        # has no password here and is never matched
                        user = _user_who_may_open(db, payload.username)
                        stored = user.password_hash if user is not None else dummy
                        checked = True
                        if verify_password(payload.password, stored) and user:
                            db.info["acting_username"] = user.username
                            user.last_login_at = datetime.now(timezone.utc)
                            db.commit()
                            _record_login_attempt(db, request, success=True)
                            session.clear()
                            session["authenticated"] = True
                            remember_this_start(session)
                            if served_companies.enabled():
                                session[served_companies.SESSION_FILE_KEY] = target
                            remember_this_company(session)
                            _stash_user(request, user)
                            _note_sign_in(session, target, user)
                            if started:
                                _keep_keyring_current(user, payload.password)
                            signed_in = True
                        else:
                            _record_login_attempt(db, request, success=False)
                    finally:
                        db.close()
        except Exception:
            # a company that cannot be opened now: the same refusal
            logger.warning("a company's own sign-in could not be checked")
            signed_in = False
    if not checked:
        verify_password(payload.password, dummy)
    if not signed_in:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=SIGN_IN_REFUSAL
        )
    return {"status": "ok", "authenticated": True}


# ---------------------------------------------------------------------------
# What the other sign-in routes ask (app/routes/auth.py, app/main.py)
# ---------------------------------------------------------------------------


def status_before_a_company(request: Request, unavailable: str | None = None) -> dict:
    """GET /api/auth/status for a caller who is not in a company, on an
    install with a firm profile. To one who has not signed in: nothing of
    any company (no name, no usernames, no logo, no list, no count), the
    same answer whatever cookie or header the request carries. To a firm
    person who has signed in: the companies they have an active row in."""
    from app.routes.auth import _desktop_window

    firm: dict = {"sign_in": True}
    out = {
        "setup_needed": False,
        "authenticated": False,
        "multi_user": False,
        "company_name": "",
        "accountants_copy": None,
        "desktop": _desktop_window(request),
        "firm": firm,
    }
    username = firm_users.identity(request.session)
    if username is None:
        return out
    record = firm_store.person(username) or {}
    must_change = bool(request.session.get(firm_users.SESSION_MUST_CHANGE_KEY))
    firm.update(
        signed_in=True,
        username=username,
        display_name=record.get("display_name") or "",
        must_change_password=must_change,
        companies=[] if must_change else firm_users.granted_companies(username),
    )
    if unavailable:
        out["company_unavailable"] = unavailable
    return out


def trim_status(request: Request, out: dict) -> dict:
    """The status of a session that is in a company, on an install with a
    firm profile. A firm person is told of the companies their rows grant,
    and no others; a company's own user of that one company alone. A
    session the status found ended is answered as one not in a company."""
    if getattr(request.state, "token_principal", None) or _is_a_program(request):
        return out  # a program is told of its own company alone, as before
    if not out.get("authenticated"):
        return status_before_a_company(request)
    username = firm_users.identity(request.session)
    if username is None:
        # a company's own user: this company, and no list
        out.pop("companies", None)
        out["firm"] = {"staff": False}
        return out
    here = served_companies.current_file()
    out["companies"] = [
        {**c, "current": c["file"] == here, "opens": True}
        for c in firm_users.granted_companies(username)
    ]
    # several people work in a firm's company, whatever it has of its own
    out["multi_user"] = True
    out["firm"] = {
        "staff": True,
        "name": firm_store.firm_name(),
        "admin": firm_store.is_admin(username),
    }
    return out


def _is_a_program(request: Request) -> bool:
    from app.routes.auth import _a_program

    return _a_program(request)


def choose_company(request: Request, target: str) -> dict:
    """POST /api/auth/company on an install with a firm profile: decided by
    the grant. A caller who has not signed in is refused before the name is
    looked at; a firm person enters a company their row grants; every
    other name (not served, not theirs, not open now) is one answer."""
    from app.routes.auth import _sign_out_ended, _wait_for_the_restore
    from app.services.auth import RESTORING_MESSAGE

    _no_token(request)
    session = request.session
    refusal = sign_in_refusal(session)
    if refusal == RESTORING_MESSAGE:
        _wait_for_the_restore()
    if refusal is not None:
        # the sign-in to the company left has ended; the firm sign-in is
        # checked on its own below
        firm = _firm_part(session)
        _sign_out_ended(session)
        session.update(firm)
    username = firm_users.identity(session)
    if username is None:
        if session.get("authenticated") is True:
            # a company's own user works in that company and no other
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=served_companies.NOT_SERVED,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=NOT_SIGNED_IN
        )
    if session.get(firm_users.SESSION_MUST_CHANGE_KEY):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=ONE_TIME_FIRST
        )
    if not enter_company(request, username, target):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=served_companies.NOT_SERVED
        )
    return {"status": "ok", "authenticated": True}


def may_see_logo(request: Request, file: str | None) -> bool:
    """Whether this caller is shown a company's logo on an install with a
    firm profile: signed in, and the company is the one the session is in,
    or (a firm person) one their row grants that is already open. Never a
    caller who has not signed in."""
    session = request.session
    if session.get("authenticated") is not True:
        return False
    try:
        if sign_in_refusal(session) is not None:
            return False
    except Exception:
        return False
    if file is None or file == served_companies.current_file():
        return True
    username = firm_users.identity(session)
    if username is None or not _served(file):
        return False
    if not db_module.company_engine_is_open(file):
        return False  # a logo is never a reason to open a company file
    try:
        with use_company(file):
            db = db_module.SessionLocal()
            try:
                return firm_users.firm_row(db, username) is not None
            finally:
                db.close()
    except Exception:
        return False


def companies_for(request: Request, companies: list[dict]) -> list[dict]:
    """GET /api/companies on an install with a firm profile: the companies
    this person's rows grant, or for a company's own user the one they are
    in. Never the firm's whole client list."""
    username = firm_users.identity(request.session)
    if username is None:
        return [c for c in companies if c.get("is_current")]
    granted = {c["file"] for c in firm_users.granted_companies(username)}
    return [c for c in companies if c.get("is_current") or c.get("file") in granted]


FIRM_ADMIN_ONLY = "Only a firm administrator does this on the firm's install."


def require_firm_admin_here(request: Request) -> str:
    """For a gated route that changes the install itself (a new company):
    the signed-in person is a firm administrator. Returns the username."""
    if getattr(request.state, "token_principal", None):
        raise HTTPException(status_code=403, detail=TOKEN_REFUSAL)
    username = firm_users.identity(request.session)
    if username is None or not firm_store.is_admin(username):
        raise HTTPException(status_code=403, detail=FIRM_ADMIN_ONLY)
    return username
