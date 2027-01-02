# ============================================================================
# SlowBooks Pro — turning an install that has companies into a firm, and
# back (#1961, stage 2). The work is app/services/firm_conversion.py.
#
# Before there is a firm profile, for an administrator signed in to a
# company with that company's own sign-in:
#
#   GET  /api/auth/firm/convert         → whether it can be done here, and
#                                         what it changes, in words
#   POST /api/auth/firm/convert         → make the firm profile; this person
#                                         is its first administrator
#
# Once there is one, for a firm administrator (a run each, read with
# GET /api/auth/firm/runs/{id}):
#
#   POST /api/auth/firm/companies/survey   → where each company stands, and
#                                            each one's own sign-in address
#   POST /api/auth/firm/companies/prove    → check a company administrator's
#                                            username and password against
#                                            the companies not in the firm
#   POST /api/auth/firm/companies/bring-in → bring the proved companies in
#   POST /api/auth/firm/remove             → look at whether the firm profile
#                                            can be removed, or remove it
#
# Like the rest of /api/auth/firm/: outside the central gate, each checking
# the session itself, and never an API token.
# ============================================================================

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes import firm as firm_routes
from app.routes.firm import _firm_admin, _no_token, _sentence
from app.schemas.common import StrictModel
from app.services import firm_companies, firm_conversion, firm_store, firm_users
from app.services.audit import log_event
from app.services.auth import sign_in_refusal
from app.services.rate_limit import limiter, sign_in_address

router = APIRouter(prefix="/api/auth/firm", tags=["firm"])
logger = logging.getLogger(__name__)

ALREADY_A_FIRM = "This install already has a firm profile."
SINGLE_SIGN_ON = (
    "Single sign-on is set up on this install. A firm profile has a sign-in "
    "of its own, so it cannot be set up here."
)
ADMIN_OF_THE_COMPANY = (
    "Sign in to a company as one of its administrators, with that company's "
    "own username and password, to set up a firm profile."
)
WRONG_FIRM_PASSWORD = "That is not your password."
# On a server serving several companies (said before the administrator
# confirms, and when it stops them)
EVERY_COMPANY = (
    "This server serves several companies, and a firm profile changes the "
    "sign-in page of every one of them. So it takes an administrator's "
    "sign-in for each company: yours for the companies you administer with "
    "the password above, and another administrator's username and password "
    "for any you do not."
)
NAMES_SHOWN = 10
OTHER_SIGN_INS = 10
# the audit log of the company the person is signed in to
AUDIT_TABLE = "firm_profile"
AUDIT_WORDS = (
    "Setting up a firm profile: other administrators' sign-ins were given, "
    "and some were not an administrator's in any company."
)


def _not_every_company(names: list[str]) -> str:
    shown = ", ".join(names[:NAMES_SHOWN])
    more = len(names) - NAMES_SHOWN
    if more > 0:
        shown += f" and {more} more"
    return (
        "Nothing was changed. A firm profile changes the sign-in page of every "
        "company on this server, and no administrator's sign-in given here "
        f"opens: {shown}. Add an administrator's username and password for "
        "each, and set the firm profile up again."
    )


# Said before the administrator confirms, as they are.
WHAT_CHANGES = (
    "The sign-in page changes for everyone, at once: it asks for a firm "
    "username and password, and names no company.",
    "You become the firm's first administrator, with the firm username and "
    "password you choose here. Your sign-in in each company stays as it is.",
    "No company is changed. Each one stays out of the firm, with its own "
    "users and passwords, until an administrator of that company brings it "
    "in with that company's own username and password.",
    "Every company gets a sign-in address of its own. Until a company is "
    "brought in, and for its own users after that, that address is how its "
    "people sign in.",
)
WHAT_OTHERS_SEE = (
    "The next time anyone else opens SlowBooks Pro here they see the firm's "
    "sign-in, which their own username and password do not open. Give each "
    "company's people that company's address before you go on: the list is "
    "shown next, ready to copy. In the SlowBooks Pro window on this computer, "
    'the sign-in page has a link, "Not one of the firm\'s staff?", where a '
    "company's own user types the company's sign-in code: the part of its "
    'address after "company=".'
)
WHAT_UNDOES_IT = (
    "It can be undone: Remove the firm profile, on the firm's page, puts "
    "every company back on its own sign-in."
)
WHAT_REMOVING_DOES = (
    "Every company goes back to its own sign-in page, with its own users "
    "and passwords.",
    "In each company the firm's people are turned off. They are not deleted: "
    "the audit trail names them.",
    "A company with no active administrator of its own gets the one you "
    "name below, or nothing is changed anywhere.",
    "A backup of each company is made first, and a copy of the firm's "
    "directory is kept beside the backups.",
    "The firm's directory file is moved aside in the data folder, not "
    "deleted. You are signed out.",
)


def _refusal() -> str | None:
    """Why a firm profile cannot be set up on this install, or None."""
    from app.services import oidc

    if not firm_store.supported():
        return firm_store.NOT_SUPPORTED_MESSAGE
    if firm_store.exists():
        return ALREADY_A_FIRM
    if oidc.settings():
        return SINGLE_SIGN_ON
    return None


def _company_admin(request: Request) -> None:
    """A person signed in to a company as its administrator, the session
    checked as the gate would check it. Never an API token."""
    from app.routes.auth import _sign_out_ended
    from app.services.auth import RESTORING_MESSAGE

    _no_token(request)
    session = request.session
    refusal = sign_in_refusal(session)
    if refusal is not None:
        if refusal != RESTORING_MESSAGE:
            _sign_out_ended(session)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=refusal)
    if session.get("authenticated") is not True:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=firm_routes.NOT_SIGNED_IN
        )
    if (session.get("role") or "") != firm_store.ROLE_ADMIN:
        raise HTTPException(status_code=403, detail=ADMIN_OF_THE_COMPANY)
    if session.get("must_change_password"):
        raise HTTPException(status_code=403, detail=ADMIN_OF_THE_COMPANY)


@router.get("/convert")
def firm_convert_state(request: Request):
    """Whether this install can be given a firm profile now, and what doing
    so changes, in the words the page shows before the administrator
    confirms. For an administrator signed in to a company."""
    _company_admin(request)
    refusal = _refusal()
    from app.services import served_companies

    return {
        "offered": refusal is None,
        "refusal": refusal or "",
        "companies": len(firm_companies.listed()),
        # on a server serving several: who may do this, in words
        "every_company": EVERY_COMPANY if served_companies.enabled() else "",
        "what_changes": list(WHAT_CHANGES),
        "what_others_see": WHAT_OTHERS_SEE,
        "what_undoes_it": WHAT_UNDOES_IT,
    }


class OtherSignIn(StrictModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=512)


class FirmConvert(StrictModel):
    firm_name: str = Field(..., min_length=1, max_length=200)
    username: str = Field(..., min_length=1, max_length=100)
    display_name: Optional[str] = Field(None, max_length=200)
    # the firm password this person chooses
    password: str = Field(..., min_length=1, max_length=512)
    # their password in the company they are signed in to, to prove it is
    # them at the keyboard
    current_password: str = Field(..., min_length=1, max_length=512)
    # on a server serving several companies: an administrator's sign-in for
    # each company this person does not administer with the password above
    also: Optional[list[OtherSignIn]] = Field(None, max_length=OTHER_SIGN_INS)


@router.post("/convert", status_code=201)
@limiter.limit("5/minute")
def firm_convert(request: Request, payload: FirmConvert, db: Session = Depends(get_db)):
    """Set up a firm profile on an install that already has companies. The
    person asking is an administrator of the company they are signed in to,
    proves it again with that company's password, and becomes the firm's
    first administrator with the firm password they choose.

    No company is changed: each gets a sign-in address of its own and stays
    out of the firm until it is brought in. The sign-in page changes for
    the whole install at once. The answer signs this person in to the firm,
    in no company."""
    import time

    from app.routes.company_file import _signed_in_admin
    from app.services import served_companies

    _company_admin(request)
    refusal = _refusal()
    if refusal:
        raise HTTPException(status_code=409, detail=refusal)
    user = _signed_in_admin(request, db, payload.current_password)
    if served_companies.enabled():
        # every company's decision, not one company's (see not_administered)
        sign_ins = [(user.username, payload.current_password)]
        sign_ins += [(o.username, o.password) for o in payload.also or []]
        nothing: list[int] = []
        others = firm_conversion.not_administered(sign_ins, nothing)
        # the person's own sign-in is the first; the rest were typed with it
        guessed = [at for at in nothing if at > 0]
        if guessed:
            # a sign-in given here that is an administrator's in no company:
            # a line in the log of the company this person is signed in to,
            # with the counts and never what was typed
            log_event(
                db,
                table_name=AUDIT_TABLE,
                record_id=0,
                action="CHECK",
                new_values={
                    "what": AUDIT_WORDS,
                    "sign_ins_given": len(sign_ins) - 1,
                    "proved_no_company": len(guessed),
                },
                source="admin",
                username=user.username,
            )
            db.commit()
        if others:
            logger.warning(
                "a firm profile was not set up: %d companies not proved", len(others)
            )
            raise HTTPException(status_code=403, detail=_not_every_company(others))
    try:
        firm_conversion.make(
            user.username,
            payload.firm_name,
            payload.username,
            payload.display_name or user.display_name or "",
            payload.password,
        )
    except firm_store.FirmExists:
        raise HTTPException(status_code=409, detail=ALREADY_A_FIRM) from None
    except firm_store.FirmError as exc:
        raise HTTPException(status_code=400, detail=_sentence(exc)) from None
    username = firm_store.clean_username(payload.username)
    record = firm_store.person(username) or {}
    session = request.session
    session.clear()
    session[firm_users.SESSION_USER_KEY] = username
    session[firm_users.SESSION_VERSION_KEY] = int(record.get("session_version") or 0)
    session[firm_users.SESSION_FIRM_KEY] = firm_store.firm_id()
    session["last_activity"] = int(time.time())
    return {"status": "ok", "authenticated": False, "username": username}


def _started(start) -> dict:
    """A run's id, with the refusals a run can be started with."""
    try:
        return {"run": start()}
    except firm_companies.Busy:
        raise HTTPException(
            status_code=409, detail=firm_companies.RUN_UNDER_WAY
        ) from None
    except firm_store.FirmError as exc:
        if str(exc) == firm_conversion.PROVING_LOCKED:
            raise HTTPException(
                status_code=429, detail=firm_conversion.PROVING_LOCKED
            ) from None
        raise HTTPException(status_code=400, detail=_sentence(exc)) from None


@router.post("/companies/survey", status_code=202)
def firm_companies_survey(request: Request):
    """Where each company on the install stands: in the firm, out of it
    with its own sign-in, or nobody's yet; and each one's own sign-in
    address. A company that has no address yet is given one. Changes no
    company."""
    me = _firm_admin(request)
    firm_store.make_missing_links(me, [c["file"] for c in firm_companies.listed()])
    return _started(lambda: firm_conversion.survey_run(me))


class Prove(StrictModel):
    # a company's own administrator
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=512)
    # only these companies; left out, every company not in the firm
    files: Optional[list[str]] = Field(None, max_length=2000)


@router.post("/companies/prove", status_code=202)
@limiter.limit("5/minute")
def firm_companies_prove(request: Request, payload: Prove):
    """Prove to be an administrator of companies that are not in the firm:
    one username and password, checked against each such company's own
    users. Each company answers for itself; a username that is not there, a
    user who is not an administrator and a wrong password are one answer.
    An attempt that any company refuses is a failed one, and ten failed
    attempts in a row lock proving for 15 minutes.
    Nothing is changed: the run's id is what bring-in takes, for 30
    minutes."""
    me = _firm_admin(request)
    return _started(
        lambda: firm_conversion.prove_run(
            me, payload.username, payload.password, payload.files
        )
    )


class BringIn(StrictModel):
    # the id of the finished run that proved them
    proof: str = Field(..., min_length=1, max_length=100)
    # {company file: {one of its own users: the firm person they are}}; a
    # user not named stays one of the company's own
    companies: dict[str, dict[str, str]] = Field(..., max_length=2000)


@router.post("/companies/bring-in", status_code=202)
def firm_companies_bring_in(request: Request, payload: BringIn):
    """Bring companies into the firm: only those the named run proved, each
    backed up first. In each, the firm's staff get rows with their firm
    roles, and every one of its own users stays as they are unless matched
    here to a firm person by name. A company that would be left with no
    active administrator is left as it is."""
    me = _firm_admin(request)
    proved = firm_conversion.proved_files(me, payload.proof)
    if proved is None:
        raise HTTPException(status_code=409, detail=firm_conversion.PROOF_OLD)
    return _started(lambda: firm_conversion.bring_in_run(me, proved, payload.companies))


class RemoveFirm(StrictModel):
    # true: only look, and say what stops it
    check: bool = False
    # an administrator to give each company that has none of its own
    admin_username: Optional[str] = Field(None, max_length=100)
    admin_password: Optional[str] = Field(None, max_length=512)
    # the firm administrator's own password (not needed to look)
    password: Optional[str] = Field(None, max_length=512)


@router.post("/remove", status_code=202)
@limiter.limit("5/minute")
def firm_remove(request: Request, payload: RemoveFirm):
    """Remove the firm profile. Allowed only when every company of the firm
    has an active administrator of its own, or is given one here; if one
    company stops it, nothing is changed anywhere and the run names it.
    Otherwise each company is backed up, its firm rows turned off and its
    own sign-in put back, and the firm's directory file is moved aside, not
    deleted. With check, only looks."""
    me = _firm_admin(request)
    name = firm_store.clean_username(payload.admin_username or "") or None
    if name or payload.admin_password:
        problem = firm_conversion._new_admin_problem(
            payload.admin_username or "", payload.admin_password or ""
        )
        if problem:
            raise HTTPException(status_code=400, detail=problem)
    if payload.check:
        return _started(lambda: firm_conversion.check_run(me, name))
    if (
        not payload.password
        or firm_store.check_sign_in(
            me, payload.password, address=sign_in_address(request)
        )
        is None
    ):
        raise HTTPException(status_code=403, detail=WRONG_FIRM_PASSWORD)
    return _started(
        lambda: firm_conversion.remove_run(me, name, payload.admin_password)
    )


@router.get("/remove")
def firm_remove_words(request: Request):
    """What removing the firm profile does, in the words the page shows
    before the administrator confirms."""
    _firm_admin(request)
    return {"what_it_does": list(WHAT_REMOVING_DOES)}
