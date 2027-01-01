# ============================================================================
# User management (Server Edition) — admin-only via the RBAC middleware
# (/api/users is an admin write prefix; reads are role-gated in-route so
# non-admins never enumerate accounts either).
#
# No DELETE on purpose: users deactivate, they don't disappear — their
# username stays meaningful in the audit trail forever.
# ============================================================================

import re
from typing import Optional

from datetime import date, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from app.schemas.common import StrictModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.users import (
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_BOOKKEEPER,
    ROLE_READONLY,
    VALID_ROLES,
    User,
)
from app.services.donor_privacy import READONLY_ONLY
from app.services import firm_store, firm_users, oidc
from app.services.auth import MIN_PASSWORD_LEN, hash_password, one_time_password


def _utc_iso(stamp):
    """A stored timestamp as ISO text with its zone: SQLite's are naive UTC,
    and a browser reads a naive stamp as local, which put "Last login" and
    "Last used" on tomorrow's date from 7 pm Central (2.23.2 gate, NEW-110).
    The backups list sends "+00:00" and is right; so do these now."""
    if stamp is None:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.isoformat()


router = APIRouter(prefix="/api/users", tags=["users"])

_USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9._-]{2,49}")


def _require_admin(request: Request) -> None:
    if (request.session.get("role") or "admin") != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")


# Can run payroll (#2010): the box an API token has had since #755, on a
# person's sign-in. A Bookkeeper's only.
BOOKKEEPER_ONLY = (
    "Can run payroll is for a Bookkeeper's sign-in: an Administrator already "
    "runs payroll, and an Accountant's or a Read-only sign-in cannot be "
    "given it."
)
NOT_YOUR_OWN = (
    "You cannot give your own sign-in Can run payroll; another administrator can."
)


def _is_own_row(request: Request, user: User) -> bool:
    from app.services.auth import SESSION_USER_ID_KEY

    return request.session.get(SESSION_USER_ID_KEY) == user.id


def _user_out(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "display_name": u.display_name,
        "role": u.role,
        "auth_source": u.auth_source,
        "is_active": u.is_active,
        "created_at": _utc_iso(u.created_at),
        "last_login_at": _utc_iso(u.last_login_at),
        # an invited sign-in (#345): the day it ends, and whether its
        # one-time password is still the one it has
        "expires_on": u.expires_on.isoformat() if u.expires_on else None,
        "ended": bool(u.expires_on and date.today() > u.expires_on),
        "must_change_password": bool(u.must_change_password),
        # Hide donor identity (#1969): what the gate honors, so a Read-only
        # user's only
        "hide_donor_identity": bool(u.role == ROLE_READONLY and u.hide_donor_identity),
        # Can run payroll (#2010): what the gate honors, so a Bookkeeper's only
        "allow_payroll": bool(u.role == ROLE_BOOKKEEPER and u.allow_payroll),
    }


def _other_active_admin_exists(db: Session, user: User) -> bool:
    others = db.query(User).filter(
        User.auth_source == "local",
        User.role == ROLE_ADMIN,
        User.is_active,
        User.id != user.id,
    )
    if oidc.settings():
        others = others.filter(User.expires_on.is_(None))
    return others.count() > 0


def _another_admin_of_a_firm_company(db: Session, user: User) -> bool:
    return (
        db.query(User)
        .filter(
            User.auth_source.in_(("local", firm_users.FIRM)),
            User.role == ROLE_ADMIN,
            User.is_active,
            User.id != user.id,
        )
        .count()
        > 0
    )


class UserCreate(StrictModel):
    username: str = Field(..., min_length=3, max_length=50)
    display_name: str = Field("", max_length=200)
    password: str = Field(..., min_length=1, max_length=512)
    role: str = Field(...)
    # Hide donor identity (#1969): a Read-only user only
    hide_donor_identity: bool = False
    # Can run payroll (#2010): a Bookkeeper only
    allow_payroll: bool = False


class UserUpdate(StrictModel):
    display_name: Optional[str] = Field(None, max_length=200)
    role: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = Field(None, max_length=512)
    # the day a sign-in ends (#345); sent as null, it no longer ends
    expires_on: Optional[date] = None
    # Hide donor identity (#1969): a Read-only user only
    hide_donor_identity: Optional[bool] = None
    # Can run payroll (#2010): a Bookkeeper only; cleared when the role
    # changes to another
    allow_payroll: Optional[bool] = None


class InvitePayload(StrictModel):
    """Invite your accountant (#345): a sign-in with a one-time password,
    the Accountant role unless another is asked for, and an end date if
    the engagement has one."""

    username: str = Field(..., min_length=3, max_length=50)
    display_name: str = Field("", max_length=200)
    role: str = ROLE_ACCOUNTANT
    expires_on: Optional[date] = None


@router.get("")
def list_users(request: Request, db: Session = Depends(get_db)):
    _require_admin(request)
    return [_user_out(u) for u in db.query(User).order_by(User.id).all()]


@router.post("", status_code=201)
def create_user(payload: UserCreate, request: Request, db: Session = Depends(get_db)):
    _require_admin(request)
    username = payload.username.strip().lower()
    if not _USERNAME_RE.fullmatch(username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-50 characters: letters, digits, . _ -",
        )
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if len(payload.password) < MIN_PASSWORD_LEN:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {MIN_PASSWORD_LEN} characters",
        )
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Username already exists")
    if payload.hide_donor_identity and payload.role != ROLE_READONLY:
        raise HTTPException(status_code=400, detail=READONLY_ONLY)
    if payload.allow_payroll and payload.role != ROLE_BOOKKEEPER:
        raise HTTPException(status_code=400, detail=BOOKKEEPER_ONLY)
    if _a_firm_persons_username(username):
        # A local user under a firm person's username would keep that
        # person from ever being added to this company. The firm's own
        # staff are told why; a company's own administrator is told only
        # that the name cannot be used, not who is in the firm.
        raise HTTPException(
            status_code=409,
            detail=(
                FIRM_USERNAME_TAKEN
                if _firm_person_asking(request)
                else USERNAME_NOT_AVAILABLE
            ),
        )
    user = User(
        username=username,
        display_name=payload.display_name.strip() or username.title(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
        hide_donor_identity=payload.hide_donor_identity,
        allow_payroll=payload.allow_payroll,
    )
    db.add(user)
    db.commit()
    return _user_out(user)


# ---------------------------------------------------------------------------
# Firm staff in this company (#1961). A company on an install with a firm
# profile starts with the firm's staff in it; an administrator of the
# company changes a person's role here or takes them out with the routes
# above, and adds a person who joined the firm later with these. Only the
# firm's own staff are told who is in the firm: a company's own
# administrator (a client's) sees the people in their company and no more.
# ---------------------------------------------------------------------------

FIRM_USERNAME_TAKEN = (
    "That username is one of the firm's staff. Add them under Firm staff "
    "in this company instead."
)
NOT_A_FIRM_COMPANY = "This company does not belong to a firm profile on this install."
FIRM_STAFF_ONLY = "Only the firm's own staff add firm staff to a company."
NOT_IN_THE_FIRM = "No such person in the firm, or their sign-in is off."


USERNAME_NOT_AVAILABLE = "That username cannot be used in this company. Choose another."


def _a_firm_persons_username(username: str) -> bool:
    try:
        return firm_store.person(username) is not None
    except firm_store.FirmError:
        return False  # a firm profile that cannot be read refuses nothing here


def _firm_person_asking(request: Request) -> str | None:
    return firm_users.identity(request.session)


def _firm_admin_of_this_company(request: Request, db: Session) -> None:
    _require_admin(request)
    if not firm_store.exists() or not firm_users.belongs(db):
        raise HTTPException(status_code=409, detail=NOT_A_FIRM_COMPANY)
    if _firm_person_asking(request) is None:
        raise HTTPException(status_code=403, detail=FIRM_STAFF_ONLY)


@router.get("/firm-staff")
def firm_staff_not_here(request: Request, db: Session = Depends(get_db)):
    """The firm's people who are not in this company yet (their sign-in on
    in the firm, no row here), for its Users page to offer. For one of the
    firm's staff who is an administrator of this company."""
    _firm_admin_of_this_company(request, db)
    here = {name for (name,) in db.query(User.username).all()}
    return [
        {
            "username": username,
            "display_name": record.get("display_name") or "",
            "role": record.get("role") or "",
        }
        for username, record in firm_store.active_people()
        if username not in here
    ]


class FirmUserAdd(StrictModel):
    username: str = Field(..., min_length=1, max_length=100)
    # left out, the role the firm gave them
    role: Optional[str] = None


@router.post("/firm", status_code=201)
def add_firm_user(
    payload: FirmUserAdd, request: Request, db: Session = Depends(get_db)
):
    """Put one of the firm's people in this company, with a role here. The
    row has no password: they sign in with the firm's sign-in."""
    _firm_admin_of_this_company(request, db)
    username = firm_store.clean_username(payload.username)
    record = firm_store.person(username)
    if record is None or not record.get("is_active"):
        raise HTTPException(status_code=404, detail=NOT_IN_THE_FIRM)
    role = payload.role or record.get("role")
    if role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(
        username=username,
        display_name=record.get("display_name") or username.title(),
        password_hash=firm_users.NO_PASSWORD,
        auth_source=firm_users.FIRM,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    firm_users.forget_grants()
    return _user_out(user)


@router.put("/{user_id}")
def update_user(
    user_id: int, payload: UserUpdate, request: Request, db: Session = Depends(get_db)
):
    _require_admin(request)
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if user.auth_source == "oidc" and payload.password is not None:
        raise HTTPException(409, "Password managed by your identity provider")
    if user.auth_source == firm_users.FIRM and payload.password is not None:
        # a firm person's password is the firm directory's (#1961): a row
        # in a company never carries one
        raise HTTPException(409, firm_users.PASSWORD_REFUSAL)
    if user.auth_source == "oidc" and payload.role is not None:
        raise HTTPException(409, "Role managed by your identity provider")
    demoting = payload.role is not None and payload.role != ROLE_ADMIN
    deactivating = payload.is_active is False
    # With single sign-on, a password administrator is the way back in when
    # the provider is down, so one must stay whose sign-in never ends. An
    # install without it keeps the rule it always had.
    ending = payload.expires_on is not None and oidc.settings() is not None
    # captured before the row is mutated: a role that is merely re-set to its
    # current value should not end the user's sessions
    role_changed = payload.role is not None and payload.role != user.role
    if (
        user.role == ROLE_ADMIN
        and user.is_active
        and user.auth_source == "local"
        and (demoting or deactivating or ending)
        and not _other_active_admin_exists(db, user)
    ):
        raise HTTPException(
            status_code=409,
            detail="Cannot remove the last active admin",
        )
    if (
        user.role == ROLE_ADMIN
        and user.is_active
        and user.auth_source == firm_users.FIRM
        and (demoting or deactivating)
        and not _another_admin_of_a_firm_company(db, user)
    ):
        # a firm's company (#1961) keeps an administrator too: a firm
        # person's row or a sign-in of the company's own
        raise HTTPException(
            status_code=409,
            detail="Cannot remove the last active admin",
        )

    if payload.role is not None:
        if payload.role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail="Invalid role")
        user.role = payload.role
    if payload.hide_donor_identity is not None:
        if payload.hide_donor_identity and user.role != ROLE_READONLY:
            raise HTTPException(status_code=400, detail=READONLY_ONLY)
        user.hide_donor_identity = payload.hide_donor_identity
    elif user.role != ROLE_READONLY:
        # the box does not follow a user to another role
        user.hide_donor_identity = False
    if payload.allow_payroll:
        if user.role != ROLE_BOOKKEEPER:
            raise HTTPException(status_code=400, detail=BOOKKEEPER_ONLY)
        # an administrator stepping down to Bookkeeper does not hand
        # themselves payroll on the way
        if _is_own_row(request, user):
            raise HTTPException(status_code=403, detail=NOT_YOUR_OWN)
        user.allow_payroll = True
    elif payload.allow_payroll is False or user.role != ROLE_BOOKKEEPER:
        # cleared when asked, and when the role is no longer Bookkeeper: the
        # box does not follow a user to another role, or come back with it.
        # No sign-in is ended by the box: the gate reads it on each request.
        user.allow_payroll = False
    if payload.display_name is not None:
        user.display_name = payload.display_name.strip()
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password:
        if len(payload.password) < MIN_PASSWORD_LEN:
            raise HTTPException(
                status_code=400,
                detail=f"Password must be at least {MIN_PASSWORD_LEN} characters",
            )
        user.password_hash = hash_password(payload.password)
        # an administrator's reset is a one-time password too
        user.must_change_password = True
    ended = False
    if "expires_on" in payload.model_fields_set:
        user.expires_on = payload.expires_on
        ended = payload.expires_on is not None and date.today() > payload.expires_on
    # revocable sessions: deactivating, demoting, resetting the password or
    # ending the sign-in (an end date already past) ends that user's
    # existing sessions on their next request — the point of each of those
    # actions — rather than leaving them live until the idle timeout
    if deactivating or role_changed or payload.password or ended:
        from app.services.auth import bump_session_version

        bump_session_version(user)
    db.commit()
    if user.auth_source == firm_users.FIRM:
        # the list of companies this person is offered is worked out again
        firm_users.forget_grants()
    # an administrator removed, demoted or reset no longer unlocks the
    # company file (#290); a reset one is wrapped again once they set a
    # password of their own
    if demoting or deactivating or payload.password:
        from app.services import company_file, company_keyring

        path = company_file.active_path()
        if path is not None and company_keyring.exists(path):
            company_keyring.forget(path, user.username)
    return _user_out(user)


@router.post("/invite", status_code=201)
def invite_user(
    payload: InvitePayload, request: Request, db: Session = Depends(get_db)
):
    """Invite your accountant (#345): creates the sign-in with a one-time
    password, shown once in the answer with the address to send; the person
    sets their own password at the first sign-in, and the sign-in stops on
    the end date if one is given."""
    _require_admin(request)
    username = payload.username.strip().lower()
    if not _USERNAME_RE.fullmatch(username):
        raise HTTPException(
            status_code=400,
            detail="Username must be 3-50 characters: letters, digits, . _ -",
        )
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if payload.expires_on is not None and payload.expires_on < date.today():
        raise HTTPException(
            status_code=400,
            detail="The end date is already past; pick a day from today on.",
        )
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Username already exists")
    if _a_firm_persons_username(username):
        # as in create_user: never a local user under a firm person's name
        raise HTTPException(
            status_code=409,
            detail=(
                FIRM_USERNAME_TAKEN
                if _firm_person_asking(request)
                else USERNAME_NOT_AVAILABLE
            ),
        )
    one_time = one_time_password()
    user = User(
        username=username,
        display_name=payload.display_name.strip() or username.title(),
        password_hash=hash_password(one_time),
        role=payload.role,
        is_active=True,
        must_change_password=True,
        expires_on=payload.expires_on,
    )
    db.add(user)
    db.commit()
    out = _user_out(user)
    out["password"] = one_time  # shown once; never stored or logged
    out["address"], out["note"] = _invite_address(request)
    return out


DESKTOP_ADDRESS_NOTE = (
    "this computer only: the desktop app serves itself. For an accountant "
    "elsewhere, send an Accountant's Copy (Companies, Send to accountant) or "
    "run Server Edition"
)


def _invite_address(request: Request) -> tuple[str, str]:
    """The address the accountant signs in at, and a note when it reaches
    nobody else: the one this request came to, by its Host header. The
    desktop app's server listens on loopback alone, so its address is this
    computer's only and the note says so (2.24.0 gate, NEW-150 / W-23: a LAN
    address was given that answered nothing). A server reached by loopback
    (Server Edition on the host itself) gets the machine's LAN address; a
    server's host name is kept as typed."""
    import ipaddress
    import os
    import socket

    host = (request.headers.get("host") or request.url.netloc or "").strip()
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
    name, _, port = host.partition(":")
    loopback = name in ("localhost", "")
    if not loopback:
        try:
            loopback = ipaddress.ip_address(name).is_loopback
        except ValueError:
            loopback = False
    desktop = (
        os.environ.get("SLOWBOOKS_DESKTOP") == "1"
        and os.environ.get("SLOWBOOKS_SERVER_MODE") != "1"
    )
    if loopback and desktop:
        return (
            f"{scheme}://{name or '127.0.0.1'}{':' + port if port else ''}",
            DESKTOP_ADDRESS_NOTE,
        )
    if loopback:
        lan = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect(("8.8.8.8", 80))
                lan = s.getsockname()[0]
            finally:
                s.close()
        except OSError:
            lan = None
        if lan and not ipaddress.ip_address(lan).is_loopback:
            name = lan
    return f"{scheme}://{name}{':' + port if port else ''}", ""
