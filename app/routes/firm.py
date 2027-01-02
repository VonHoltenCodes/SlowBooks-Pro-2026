# ============================================================================
# SlowBooks Pro — the firm profile's sign-in (#1961)
#
#   GET  /api/auth/firm/offer          → whether first-run setup may offer
#                                        a firm profile (a fresh install)
#   POST /api/auth/firm/setup          → make the firm profile and its first
#                                        person, the firm's administrator
#   POST /api/auth/firm/company-setup  → set up the firm's first company
#   POST /api/auth/firm/login          → who you are: one password, checked
#                                        once, in the firm directory
#   POST /api/auth/firm/password       → a firm person's own new password
#   POST /api/auth/firm/recover        → a firm administrator's new password,
#                                        set with one of their recovery codes
#   POST /api/auth/firm/recovery-codes → a firm administrator's own set of
#                                        ten recovery codes, shown once
#   POST /api/auth/firm/recovery-codes/saved → "I have saved these codes"
#   POST /api/auth/firm/company-login  → one company's own (local) user, by
#                                        that company's direct sign-in code
#
# and, for a firm administrator (Firm Staff):
#
#   GET  /api/auth/firm/staff                          → the firm's people
#   POST /api/auth/firm/staff                          → add a person
#   PUT  /api/auth/firm/staff/{username}               → name, role, on/off
#   POST /api/auth/firm/staff/{username}/reset-password
#   GET  /api/auth/firm/activity                       → the firm's own log
#   GET/POST/DELETE /api/auth/firm/company-link        → the direct sign-in
#                                        address of the company signed in to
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
from app.services import firm_store, firm_users, firm_window, served_companies
from app.services.auth import (
    remember_this_company,
    remember_this_start,
    restore_under_way,
    sign_in_refusal,
)
from app.services.rate_limit import limiter, sign_in_address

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
# A firm administrator is shown their recovery codes, and says they saved
# them, before they open a company.
RECOVERY_CODES_FIRST = "Save your recovery codes first."
# One answer for a wrong code, a username that is not there, a person who
# is not a firm administrator, a sign-in turned off and one that is locked.
RECOVERY_REFUSAL = "That username and recovery code did not work."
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
        # the window serving a firm starts on a file that is no company
        return not firm_window.on()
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

    The tenth wrong password from one address locks that person's sign-in
    from that address for fifteen minutes, on top of the five a minute this
    route allows one address; the person still signs in from another. A
    wrong password, a username that is not in the firm, a sign-in turned
    off and a locked one get the same answer, after the same one check.

    The answer says whether the session is in a company now
    (`authenticated`); when it is not, `companies` lists the ones this
    person can open (POST /api/auth/company opens one), and
    `must_change_password` says a one-time password has to be replaced
    first (POST /api/auth/firm/password). `recovery_codes_owed` says a firm
    administrator is to be shown their recovery codes first
    (POST /api/auth/firm/recovery-codes)."""
    _firm_or_404()
    _no_token(request)
    found = firm_store.check_sign_in(
        payload.username, payload.password, address=sign_in_address(request)
    )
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
    if firm_store.recovery_owed(record):
        # a firm administrator who has not been shown their recovery codes
        # yet (POST /api/auth/firm/recovery-codes): no company until then
        return {"status": "ok", "authenticated": False, "recovery_codes_owed": True}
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
            or firm_store.check_sign_in(
                username, payload.current_password, address=sign_in_address(request)
            )
            is None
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
    if _codes_owed(username):
        return {"status": "ok", "authenticated": False, "recovery_codes_owed": True}
    return _open_first_company(request, username, remembered)


def _codes_owed(username: str) -> bool:
    """Whether this firm person is an administrator still to be shown
    their recovery codes (or to say they saved them)."""
    try:
        return firm_store.recovery_owed(firm_store.person(username))
    except firm_store.FirmError:
        return False


class FirmRecover(StrictModel):
    username: str = Field(..., min_length=1, max_length=100)
    code: str = Field(..., min_length=1, max_length=100)
    new_password: str = Field(..., min_length=1, max_length=512)


@router.post("/recover")
@limiter.limit("5/minute")
def firm_recover(request: Request, payload: FirmRecover):
    """A firm administrator who has forgotten their password sets a new one
    with one of their ten recovery codes. The code is used up, their
    sessions end everywhere, and the firm's log says so. They then sign in
    with the new password.

    A wrong code, a username that is not in the firm, a person who is not a
    firm administrator, a sign-in turned off and a locked one get the same
    answer at the same cost, and a wrong try counts toward the same lock as
    a wrong password: the tenth from one address locks that person's
    sign-in from that address for fifteen minutes."""
    _firm_or_404()
    _no_token(request)
    problem = firm_store.password_problem(payload.new_password)
    if problem:
        # said of the password alone, before anyone is looked up
        raise HTTPException(status_code=400, detail=problem)
    try:
        done = firm_store.recover(
            payload.username,
            payload.code,
            payload.new_password,
            address=sign_in_address(request),
        )
    except firm_store.FirmError:
        done = False
    if not done:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=RECOVERY_REFUSAL
        )
    # whoever this browser was signed in as, it is nobody now
    request.session.clear()
    return {"status": "ok"}


class RecoveryCodesAsk(StrictModel):
    # the password in use, to make a new set in place of one already saved;
    # not asked of an administrator being shown their first set
    current_password: Optional[str] = Field(None, max_length=512)


@router.post("/recovery-codes")
@limiter.limit("5/minute")
def firm_recovery_codes(request: Request, payload: RecoveryCodesAsk):
    """A firm administrator's own recovery codes: ten, in the answer this
    once and never again. Each sets a new password one time
    (POST /api/auth/firm/recover).

    An administrator who has no set yet, or was shown one and has not said
    they saved it, is given a set for the asking, and says they saved it
    next (POST /api/auth/firm/recovery-codes/saved). One who has a set
    gives their current password (a wrong one counts toward the lock): the
    old codes stop working and the new ten are the answer."""
    username = _firm_admin(request)
    owed = _codes_owed(username)
    if not owed and (
        not payload.current_password
        or firm_store.check_sign_in(
            username, payload.current_password, address=sign_in_address(request)
        )
        is None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The current password is not right.",
        )
    codes = _changed(lambda: firm_store.make_recovery_codes(username, saved=not owed))
    return {"status": "ok", "codes": codes, "saved": not owed}


@router.post("/recovery-codes/saved")
def firm_recovery_codes_saved(request: Request):
    """The firm administrator says they have saved the codes they were just
    shown. The answer is the sign-in's: in a company now (`authenticated`;
    a new firm's sample company, say), or the companies to choose from."""
    username = _firm_admin(request)
    _changed(lambda: firm_store.recovery_codes_saved(username))
    session = request.session
    if session.get("authenticated") is True:
        return {"status": "ok", "authenticated": True}
    remembered = session.get(served_companies.SESSION_FILE_KEY)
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


def own_sign_in_here(request: Request) -> str | None:
    """The one company open in the desktop app's own window, when its own
    users may sign in there without an address: the window has no address
    bar to put a company's code in. Only for a company that has a direct
    sign-in address (taking the address away still shuts its own users
    out), and never on a server serving several companies."""
    from app.routes.auth import _desktop_window

    if served_companies.enabled() or not _desktop_window(request):
        return None
    started = served_companies.started_file()
    if not started:
        return None
    try:
        linked = firm_store.link_for(started) is not None
    except firm_store.FirmError:
        # a firm profile that cannot be read offers no such sign-in: the
        # sign-in page still gets its answer
        return None
    return started if linked else None


class CompanyLogin(StrictModel):
    # the company's direct sign-in code, from the address its own users
    # were given. Left out only in the desktop app's own window, which has
    # no address to type one in and has one company open.
    link: Optional[str] = Field(None, min_length=1, max_length=100)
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
    if payload.link is None:
        target = own_sign_in_here(request)
    else:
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
# A firm administrator's forgotten password, set at the computer that holds
# the books: the same proof as a company administrator's reset
# (app/routes/auth.py, reset-at-computer). The launcher sends it for its
# window with this run's window secret, and the recovery key when the open
# company file is encrypted under one; a browser, an API token and a server
# are refused.
# ---------------------------------------------------------------------------


NOT_A_FIRM_ADMIN = "That is not an active administrator of the firm."


@router.get("/reset-at-computer")
@limiter.limit("30/minute")
def firm_reset_at_computer_options(request: Request):
    """Whose firm password the window may set: the firm administrators'
    usernames, for the reset form's choice. Only the launcher can ask."""
    from app.routes.auth import WINDOW_ONLY_MESSAGE

    _firm_or_404()
    if not _from_the_launcher(request):
        raise HTTPException(status_code=403, detail=WINDOW_ONLY_MESSAGE)
    return {"admins": _admins_or_409()}


def _from_the_launcher(request: Request) -> bool:
    """A request the launcher made for its window, with this run's window
    secret (app.routes.auth._from_the_window). In the window serving a firm
    (app/services/firm_window.py) the server serves several companies, which
    that check refuses for a company administrator's reset; the firm's own
    reset is of the firm directory, a file on this computer, so the same
    three proofs are asked here: the desktop's loopback window, the secret,
    and no API token."""
    from app.routes.auth import _desktop_window, _from_the_window
    from app.services import desktop_window

    if not firm_window.on():
        return _from_the_window(request)
    if request.headers.get("authorization"):
        return False
    return _desktop_window(request) and desktop_window.secret_matches(request.headers)


def _admins_or_409() -> list[str]:
    """The firm's active administrators; a firm profile that cannot be
    read is said in its own sentence."""
    try:
        return firm_store.admin_usernames()
    except firm_store.FirmError as exc:
        raise HTTPException(status_code=409, detail=_sentence(exc)) from None


class FirmResetAtComputer(StrictModel):
    # which firm administrator; may be left out when there is one
    username: Optional[str] = Field(None, max_length=100)
    new_password: str = Field(..., min_length=1, max_length=512)
    # the recovery key the picker opened the company with, sent on by the
    # launcher; required when that file is encrypted under one
    recovery_key: Optional[str] = Field(None, max_length=200)


@router.post("/reset-at-computer")
@limiter.limit("5/minute")
def firm_reset_at_computer(request: Request, payload: FirmResetAtComputer):
    """Set a new password for a firm administrator who has forgotten
    theirs, from the desktop app's own window alone, on the proof a company
    administrator's reset takes: being at the computer that holds the
    books, or the recovery key when the open company file is encrypted
    under one. Only a firm administrator's password is set this way; anyone
    else's is reset under Firm Staff. Their other sign-ins end, and the
    firm's log says how it was done."""
    from app.routes.auth import (
        CHOOSE_ADMIN_MESSAGE,
        RESET_BY_RECOVERY_KEY,
        WINDOW_ONLY_MESSAGE,
        _proof_at_the_computer,
    )
    from app.services import company_file
    from app.services.auth import MIN_PASSWORD_LEN

    _firm_or_404()
    if not _from_the_launcher(request):
        raise HTTPException(status_code=403, detail=WINDOW_ONLY_MESSAGE)
    # In the window serving a firm this is the firm's home file, which is
    # never encrypted: the proof is being at the computer that holds the
    # firm directory, whatever cookie the launcher's own request carries.
    with use_company(None):
        path = company_file.active_path()
    if path is None:
        raise HTTPException(status_code=403, detail=WINDOW_ONLY_MESSAGE)
    if len(payload.new_password) < MIN_PASSWORD_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {MIN_PASSWORD_LEN} characters",
        )
    with use_company(None):
        how, _key = _proof_at_the_computer(path, payload.recovery_key)
    admins = _admins_or_409()
    wanted = firm_store.clean_username(payload.username or "")
    if wanted:
        if wanted not in admins:
            raise HTTPException(status_code=400, detail=NOT_A_FIRM_ADMIN)
        username = wanted
    elif len(admins) == 1:
        username = admins[0]
    else:
        raise HTTPException(status_code=400, detail=CHOOSE_ADMIN_MESSAGE)
    try:
        firm_store.reset_at_the_computer(
            username,
            payload.new_password,
            (
                "by the recovery key"
                if how == RESET_BY_RECOVERY_KEY
                else "at the computer that holds the books"
            ),
        )
    except firm_store.FirmError as exc:
        raise HTTPException(status_code=400, detail=_sentence(exc)) from None
    logger.info("a firm administrator's password was reset (%s)", how)
    return {"status": "ok", "username": username}


# ---------------------------------------------------------------------------
# Firm Staff: the firm administrator's page
# ---------------------------------------------------------------------------


def _firm_admin(request: Request) -> str:
    """The firm administrator this request is from, or a refusal. A person
    at a sign-in, never an API token; the session checked as the gate would
    check it (ended, idle, restored); the firm sign-in still good in the
    directory; a one-time password replaced; and an administrator of the
    FIRM, whatever their role in the company they are in."""
    from app.routes.auth import _sign_out_ended, _wait_for_the_restore
    from app.services.auth import RESTORING_MESSAGE

    _firm_or_404()
    _no_token(request)
    session = request.session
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
    if session.get(firm_users.SESSION_MUST_CHANGE_KEY):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=ONE_TIME_FIRST
        )
    if not firm_store.is_admin(username):
        raise HTTPException(status_code=403, detail=FIRM_ADMIN_ONLY)
    return username


def _changed(work):
    """Run a change to the directory; its refusals become answers."""
    try:
        return work()
    except firm_store.FirmError as exc:
        sentence = _sentence(exc)
        code = 404 if sentence == firm_store.NO_PERSON_MESSAGE else 409
        if sentence in _BAD_INPUT:
            code = 400
        raise HTTPException(status_code=code, detail=sentence) from None


_BAD_INPUT = frozenset(
    {
        "Username must be 3-50 characters: letters, digits, . _ -",
        "That username is kept for SlowBooks Pro itself. Choose another.",
        "Invalid role",
    }
)


@router.get("/staff")
def firm_staff(request: Request):
    """The firm's people, for a firm administrator: username, name, role,
    whether the sign-in is on, locked, or still on a one-time password.
    Never a password or its hash."""
    me = _firm_admin(request)
    return {
        "firm": firm_store.firm_name(),
        "you": me,
        "people": firm_store.people(),
        "log": firm_store.AUDIT_FILE_NAME,
    }


class StaffCreate(StrictModel):
    username: str = Field(..., min_length=1, max_length=100)
    display_name: str = Field("", max_length=200)
    role: str = Field(..., max_length=30)
    # put them in every company the firm has, with this role, as a run
    every_company: bool = False


@router.post("/staff", status_code=201)
def firm_staff_add(request: Request, payload: StaffCreate):
    """Add a person to the firm. The answer carries a one-time password,
    shown once; the person replaces it at their first sign-in. They are in
    every company made from now on, with this role. With `every_company`
    they are put in every company the firm already has too: the answer's
    `run` is that run's id (GET /api/auth/firm/runs/{id}), or `run_refused`
    says why it was not started (the person is added all the same)."""
    me = _firm_admin(request)
    made = _changed(
        lambda: firm_store.add_person(
            me, payload.username, payload.display_name, payload.role
        )
    )
    if payload.every_company:
        from app.routes.firm_companies import start_person_run

        try:
            made["run"] = start_person_run(me, made["username"], "add", None)
        except HTTPException as exc:
            made["run_refused"] = exc.detail
    return made


class StaffUpdate(StrictModel):
    display_name: Optional[str] = Field(None, max_length=200)
    role: Optional[str] = Field(None, max_length=30)
    is_active: Optional[bool] = None


@router.put("/staff/{username}")
def firm_staff_update(request: Request, username: str, payload: StaffUpdate):
    """Change a person's name, their role in the firm (the role new
    companies start them with, and whether they administer the firm), or
    turn their sign-in off or on. Turning it off ends their access to every
    company at once, open sessions included. The firm keeps one active
    administrator."""
    me = _firm_admin(request)
    return _changed(
        lambda: firm_store.update_person(
            me,
            username,
            display_name=payload.display_name,
            role=payload.role,
            is_active=payload.is_active,
        )
    )


@router.post("/staff/{username}/reset-password")
def firm_staff_reset(request: Request, username: str):
    """Give a person a new one-time password, shown once in the answer.
    Their sessions end, a lock on their sign-in is lifted, and they replace
    the password at the next sign-in."""
    me = _firm_admin(request)
    return _changed(lambda: firm_store.reset_password(me, username))


@router.get("/activity")
def firm_activity(request: Request):
    """The firm's own log, newest first: who was added, changed, turned off
    or given a new password, by whom and when; sign-ins locked after ten
    wrong passwords. Kept beside the firm directory (firm-audit.log), since
    it belongs to no one company."""
    _firm_admin(request)
    return {"lines": firm_store.audit_lines(200)}


def _company_in(request: Request) -> str:
    """The company file this session is signed in to, for an operation on
    "this company": a firm administrator who is an administrator here."""
    session = request.session
    if session.get("authenticated") is not True:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=NOT_SIGNED_IN
        )
    if (session.get("role") or "") != firm_store.ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")
    here = served_companies.current_file()
    if not here:
        raise HTTPException(status_code=409, detail=served_companies.NOT_SERVED)
    return here


def _link_out(code: str | None) -> dict:
    return {"code": code, "path": "/?company=" + code if code else None}


@router.get("/company-link")
def company_link(request: Request):
    """The direct sign-in address of the company signed in to, if it has
    one: where that company's OWN users (a client's sign-in, say) sign in,
    since a firm's sign-in screen lists no companies."""
    _firm_admin(request)
    return _link_out(firm_store.link_for(_company_in(request)))


@router.post("/company-link")
def company_link_make(request: Request):
    """Make the company's direct sign-in address, replacing the one it had
    (the old address stops working)."""
    me = _firm_admin(request)
    here = _company_in(request)
    return _link_out(_changed(lambda: firm_store.make_link(me, here)))


@router.delete("/company-link")
def company_link_remove(request: Request):
    """Take the company's direct sign-in address away: its own users can no
    longer sign in on this install until a new one is made."""
    me = _firm_admin(request)
    here = _company_in(request)
    _changed(lambda: firm_store.remove_link(me, here))
    return _link_out(None)


# ---------------------------------------------------------------------------
# First run: the firm profile, then its first company
# ---------------------------------------------------------------------------

NOT_OFFERED = (
    "A firm profile is made on a new install, before any company is set up. "
    "This install already has a company."
)
FIRST_COMPANY_REFUSAL = "This company is already set up."


def _started_company_unclaimed() -> bool:
    """Whether the company this server was started for is one nobody has
    set up. Never in the window serving a firm, whose server starts on a
    file that is no company (app/services/firm_window.py)."""
    if firm_window.on():
        return False
    try:
        with use_company(None):
            db = db_module.SessionLocal()
            try:
                return firm_users.unclaimed(db)
            finally:
                db.close()
    except Exception:
        return False


def _started_company_name() -> str:
    """The name the company this install started with was given when its
    file was made (the desktop asks for one); "My Company" is nobody's."""
    from app.services.company_service import current_manifest_name

    try:
        with use_company(None):
            name = current_manifest_name() or ""
    except Exception:
        return ""
    return "" if name == "My Company" else name


def offered() -> bool:
    """Whether first-run setup may offer a firm profile: an install that can
    hold one (the desktop app, the Windows Server Edition), has none, and
    has no company but the one it started with, which nobody has set up
    and nothing is in. Stage 1 is for new installs."""
    from app.services.company_service import manifest_list_companies

    if not firm_store.supported() or firm_store.exists():
        return False
    try:
        listed = len(manifest_list_companies())
    except Exception:
        return False
    if firm_window.on():
        # The desktop window, "Many clients" answered at its first screen:
        # the firm comes first, and there is no company at all yet.
        return listed == 0 and _home_untouched()
    from app.services import desktop_window

    if desktop_window.has_secret():
        # The desktop window with one company open, made at its first
        # screen by someone who answered "one business" there: a firm is
        # not made inside one company's window (it is the other answer).
        return False
    if listed > 1:
        return False
    return _started_company_unclaimed()


def _home_untouched() -> bool:
    """The home file the window serving a firm starts on is still nobody's:
    no password, no users, nothing posted."""
    try:
        with use_company(None):
            db = db_module.SessionLocal()
            try:
                return firm_users.unclaimed(db)
            finally:
                db.close()
    except Exception:
        return False


@router.get("/offer")
def firm_offer(request: Request):
    """Whether the first-run screen may offer a firm profile (true only on
    a new install that can hold one), and whether this kind of install can
    hold one at all. Says nothing else of the install."""
    _no_token(request)
    return {"offered": offered(), "supported": firm_store.supported()}


class FirmSetup(StrictModel):
    firm_name: str = Field(..., min_length=1, max_length=200)
    username: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = Field(None, max_length=200)
    password: str = Field(..., min_length=1, max_length=512)


@router.post("/setup")
@limiter.limit("5/minute")
def firm_setup(request: Request, payload: FirmSetup):
    """First-run setup for a firm: make the firm profile (its name) and its
    first person, who is the firm's administrator, and sign them in. Only
    on a new install (GET /api/auth/firm/offer): 409 once the install has a
    firm profile or a company. The answer signs the person in to the firm,
    in no company: a firm needs none to exist. They are shown their
    recovery codes next (POST /api/auth/firm/recovery-codes), and add a
    company when they want one (POST /api/auth/firm/company-setup).
    `first_company` says the install started with a company file nobody has
    set up, which that route then sets up instead of making another."""
    _no_token(request)
    if not firm_store.supported():
        raise HTTPException(status_code=409, detail=firm_store.NOT_SUPPORTED_MESSAGE)
    if not offered():
        raise HTTPException(status_code=409, detail=NOT_OFFERED)
    try:
        firm_store.create(
            payload.firm_name,
            payload.username,
            payload.display_name or "",
            payload.password,
        )
    except firm_store.FirmExists:
        raise HTTPException(status_code=409, detail=NOT_OFFERED) from None
    except firm_store.FirmError as exc:
        raise HTTPException(status_code=400, detail=_sentence(exc)) from None
    username = firm_store.clean_username(payload.username)
    firm_store.audit(username, "firm profile made", username, {"role": "admin"})
    _make_the_sample(username)
    record = firm_store.person(username) or {}
    session = request.session
    session.clear()
    session[firm_users.SESSION_USER_KEY] = username
    session[firm_users.SESSION_VERSION_KEY] = int(record.get("session_version") or 0)
    session[firm_users.SESSION_FIRM_KEY] = firm_store.firm_id()
    session["last_activity"] = int(time.time())
    out = {"status": "ok", "authenticated": False}
    if _first_company_waits(username):
        out["first_company"] = True
    return out


def _make_the_sample(username: str) -> None:
    """A new firm starts with the sample company (#684), so there are books
    to open and try things on before the firm has a client: made the way
    Try a sample company makes it, named a sample wherever companies are
    listed, with the firm's staff in it like any new company. Never fatal:
    a firm with no company at all still works."""
    import os

    from app.services import company_service

    if not firm_window.on() and os.environ.get("SLOWBOOKS_SERVER_MODE") != "1":
        # a server of one company (a windowless run on this computer): it
        # could not serve a second
        return
    try:
        with use_company(None):
            db = db_module.SessionLocal()
            try:
                made = company_service.create_sample_company(db)
            finally:
                db.close()
        if made.get("success"):
            firm_users.forget_grants()
            firm_store.audit(
                username, "sample company added", made.get("file") or "", {}
            )
    except Exception:
        logger.exception("The new firm's sample company was not made")


def _sample_files() -> set:
    from app.services.company_service import manifest_list_companies

    try:
        return {c["file"] for c in manifest_list_companies() if c.get("sample")}
    except Exception:
        return set()


def welcome_here(granted: list[dict], here: str | None) -> bool:
    """Whether this firm person is in the sample company of a firm that has
    no company of its own yet, as far as they can see: the Home page says
    where to go next (an administrator: Settings, Firm; anyone else: come
    back when the administrator has finished)."""
    samples = _sample_files()
    if not here or here not in samples:
        return False
    return all(c["file"] in samples for c in granted)


class FirstCompany(StrictModel):
    """A company a firm administrator adds from the firm's own page, in no
    company: what first-run setup asks of a company, without a password
    (the firm's sign-in is the password)."""

    company_name: str = Field(..., min_length=1, max_length=200)
    company_email: Optional[str] = Field(None, max_length=200)
    entity_type: Optional[str] = Field(None, max_length=30)
    llc_tax_election: Optional[str] = Field(None, max_length=30)
    use_account_numbers: Optional[str] = Field(None, max_length=5)


def _first_company_waits(username: str | None) -> bool:
    """Whether the company this install started with is still nobody's, and
    this firm person is an administrator who may set it up."""
    return bool(
        username and firm_store.is_admin(username) and _started_company_unclaimed()
    )


@router.post("/company-setup")
@limiter.limit("5/minute")
def firm_company_setup(request: Request, payload: FirstCompany):
    """A firm administrator who is signed in to the firm adds a company
    from the firm's own page, with no company open: its name and the few
    things first-run setup asks. The firm's staff are put in it with their
    roles, and the administrator who did it is signed in to it. This is how
    a firm's first company is made ("firm first, companies after"), and any
    later one; from inside a company, + New Company does the same and more.

    On an install that started with a company file nobody has set up (a
    Server Edition host's first start makes one), that file is set up
    instead of a new one being made, while it is still nobody's."""
    from app.routes.auth import save_setup_details
    from app.services import company_service
    from app.services.company_service import sync_manifest_name

    _firm_or_404()
    _no_token(request)
    session = request.session
    username = firm_users.identity(session)
    if username is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=NOT_SIGNED_IN
        )
    if session.get(firm_users.SESSION_MUST_CHANGE_KEY):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=ONE_TIME_FIRST
        )
    if not firm_store.is_admin(username):
        raise HTTPException(status_code=403, detail=FIRM_ADMIN_ONLY)
    if _codes_owed(username):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=RECOVERY_CODES_FIRST
        )
    directory = firm_store.load()
    if _started_company_unclaimed():
        with use_company(None):
            db = db_module.SessionLocal()
            try:
                if not firm_users.unclaimed(db):
                    raise HTTPException(status_code=409, detail=FIRST_COMPANY_REFUSAL)
                db.info["acting_username"] = username
                save_setup_details(db, payload)
                firm_users.seed(db, directory)
                db.commit()
                sync_manifest_name(payload.company_name)
            finally:
                db.close()
        target = served_companies.started_file()
        firm_store.audit(username, "first company set up", target or "", {})
    else:
        import os

        if not firm_window.on() and os.environ.get("SLOWBOOKS_SERVER_MODE") != "1":
            # a server of one company, and that company is set up: it
            # could not open another
            raise HTTPException(status_code=409, detail=FIRST_COMPANY_REFUSAL)
        # a new company file, made the way + New Company makes one (the
        # firm's staff are put in it as it is made)
        made = company_service.manifest_create_company(payload.company_name)
        if not made.get("success"):
            raise HTTPException(
                status_code=400,
                detail=made.get("error") or "The company could not be made.",
            )
        target = made["file"]
        try:
            with use_company(target):
                db = db_module.SessionLocal()
                try:
                    db.info["acting_username"] = username
                    save_setup_details(db, payload)
                    db.commit()
                finally:
                    db.close()
        except Exception:
            # nothing half-made is left, as + New Company leaves none
            db_module.drop_company_engines([target])
            company_service._unmake_company_file(target)
            firm_users.forget_grants()
            raise
        firm_store.audit(username, "company added", target, {})
    if not enter_company(request, username, target):
        raise HTTPException(status_code=409, detail=COMPANY_MADE_NOT_OPENED)
    return {"status": "ok", "authenticated": True}


COMPANY_MADE_NOT_OPENED = (
    "The company was made, but could not be opened now. Choose it from the "
    "list of companies."
)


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
    if out["desktop"] and firm_window.on():
        # The window serves every company of the install, as a server does:
        # the page offers no list of company files, and a company's own
        # user signs in with that company's sign-in code.
        firm["window"] = True
    if out["desktop"] and firm_store.damaged():
        # Said in the app's own window, on the computer that holds the
        # books, as the reset there says it: nobody can sign in until the
        # file is put back. A caller from anywhere else is told nothing.
        firm["unreadable"] = firm_store.DAMAGED_MESSAGE
    username = firm_users.identity(request.session)
    if username is None:
        if own_sign_in_here(request):
            # the window's one company has a sign-in of its own
            firm["own_sign_in"] = True
        return out
    record = firm_store.person(username) or {}
    must_change = bool(request.session.get(firm_users.SESSION_MUST_CHANGE_KEY))
    firm.update(
        signed_in=True,
        username=username,
        display_name=record.get("display_name") or "",
        must_change_password=must_change,
        companies=[] if must_change else firm_users.granted_companies(username),
        # Firm Staff, and the firm's companies, from the list of companies
        admin=not must_change and firm_store.is_admin(username),
    )
    if not must_change and firm_store.recovery_owed(record):
        # a firm administrator is shown their recovery codes before anything
        firm["recovery_codes_owed"] = True
    left = firm_store.recovery_left(record)
    if not must_change and left is not None:
        firm["recovery_codes_left"] = left
    if not must_change and _first_company_waits(username):
        # the install started with a company file nobody has set up: Add a
        # company sets that one up (and offers its name)
        firm["first_company"] = True
        firm["first_company_name"] = _started_company_name()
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
    granted = firm_users.granted_companies(username)
    out["companies"] = [
        {**c, "current": c["file"] == here, "opens": True} for c in granted
    ]
    # several people work in a firm's company, whatever it has of its own
    out["multi_user"] = True
    out["firm"] = {
        "staff": True,
        "name": firm_store.firm_name(),
        "admin": firm_store.is_admin(username),
    }
    if firm_window.on():
        out["firm"]["window"] = True
    if welcome_here(granted, here):
        # a new firm, in its sample company: the Home page's welcome
        out["firm"]["welcome"] = True
    if _first_company_waits(username):
        # the file this install started with is still nobody's: Add a
        # company (POST /api/auth/firm/company-setup) sets it up
        out["firm"]["first_company"] = True
    left = firm_store.recovery_left(firm_store.person(username))
    if left is not None:
        # a firm administrator's own unused recovery codes, for the notice
        out["firm"]["recovery_codes_left"] = left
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
    if session.get("authenticated") is not True and _codes_owed(username):
        # before the first company of a sign-in; a person already at work
        # in one is not stopped from switching
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=RECOVERY_CODES_FIRST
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
