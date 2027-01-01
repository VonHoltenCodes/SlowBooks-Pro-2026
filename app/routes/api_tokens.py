# ============================================================================
# API token management — admin sessions only. The middleware additionally
# blocks token principals from this whole prefix (no self-escalation), so
# only a human admin in a browser can mint or revoke tokens.
#
# The full secret appears exactly once, in the create response. No DELETE:
# tokens are revoked, for good (#434), keeping their label meaningful in
# the audit trail.
# ============================================================================

from typing import Optional

from datetime import timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from pydantic import Field
from app.schemas.common import StrictModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.api_tokens import ApiToken
from app.models.users import ROLE_ADMIN, ROLE_BOOKKEEPER, VALID_ROLES
from app.services.api_packs import (
    PERMISSION_WORDS,
    ROLE_WORDS,
    Pack,
    pack,
    pack_missing,
)
from app.services.donor_privacy import BACKUPS_REFUSAL
from app.services.api_token_service import (
    generate_token,
    hash_token,
    is_ai_label,
    is_link_label,
    looks_like_link_label,
    maker_gone,
)

# The AI assistant connection's tokens carry its own label, which the gate
# reads them by: no other token may take it, and theirs may not lose it.
LINK_LABEL_LOCKED = (
    "This token belongs to the AI assistant connection; its name can't be "
    "changed. Nothing was changed."
)
LINK_LABEL_TAKEN = (
    "That name belongs to the AI assistant connection's tokens. Choose another "
    "name. Nothing was changed."
)
# A token named for an AI assistant ends when its maker stops being an
# administrator here; renamed to something else, it would not.
AI_LABEL_KEPT = (
    'An AI assistant\'s token must keep a name that starts with "AI assistant": '
    "such a token stops working when the administrator who made it is no longer "
    "one here. Nothing was changed."
)


PACK_KEPT = (
    "A token's pack is chosen when the token is made and can't be changed. "
    "Revoke this token and make a new one. Nothing was changed."
)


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


router = APIRouter(prefix="/api/tokens", tags=["api_tokens"])


def _require_admin(request: Request) -> None:
    if (request.session.get("role") or "admin") != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="Admin role required")


def _out(t: ApiToken, db: Session) -> dict:
    limit = pack(t.pack)
    return {
        "id": t.id,
        "label": t.label,
        "token_hint": t.token_hint,
        "role": t.role,
        "is_active": t.is_active,
        "allow_backups": bool(t.allow_backups),
        # what the gate honours: on any role but bookkeeper a stored grant
        # gives nothing, so the list doesn't say it does (#755)
        "allow_payroll": t.role == ROLE_BOOKKEEPER and bool(t.allow_payroll),
        "allow_imports": t.role == ROLE_BOOKKEEPER and bool(t.allow_imports),
        "allow_tax_forms": bool(t.allow_tax_forms),
        # Hide donor identity (#1969): donor and customer records refused,
        # names numbered everywhere else.
        "hide_donor_identity": bool(t.hide_donor_identity),
        # The API pack the token is limited to (#1792), null for none. A pack
        # this version doesn't have leaves the token refused everything, and
        # the list says so.
        "pack": t.pack,
        "pack_title": limit.title if limit else None,
        "pack_missing": pack_missing(t.pack),
        "created_by": t.created_by,
        "created_at": _utc_iso(t.created_at),
        "last_used_at": _utc_iso(t.last_used_at),
        # An administrator's token from before 2.29.0 is refused on every
        # request (#659); the list says so, so it gets revoked and replaced.
        "refused": bool(t.is_active and t.role == ROLE_ADMIN),
        # An AI assistant's token stops working when the administrator who
        # made it is no longer one here; it is still active, and the list
        # says why it does not work.
        "maker_gone": maker_gone(db, t),
    }


class TokenCreate(StrictModel):
    label: str = Field(..., min_length=1, max_length=100)
    # Required, except with a pack: the token then has the pack's own.
    role: Optional[str] = None
    # Make, list and download this company's backups on top of the role
    # (#434): an import tool's safety net. Never restore.
    allow_backups: bool = False
    # Run payroll / run the migration imports on top of a bookkeeper's
    # role (#755). Bookkeeper tokens only.
    allow_payroll: bool = False
    allow_imports: bool = False
    # Read the tax forms on top of any role (#1755). Never a write.
    allow_tax_forms: bool = False
    # Hide donor identity (#1969), on any role. Never with allow_backups.
    hide_donor_identity: bool = False
    # Limit the token to one API pack, by its key (#1792). The role and the
    # permissions are then the pack's own and can be left out.
    pack: Optional[str] = None


class TokenUpdate(StrictModel):
    is_active: Optional[bool] = None
    label: Optional[str] = Field(None, min_length=1, max_length=100)
    allow_backups: Optional[bool] = None
    allow_payroll: Optional[bool] = None
    allow_imports: Optional[bool] = None
    allow_tax_forms: Optional[bool] = None
    hide_donor_identity: Optional[bool] = None
    # Never changed after the token is made: here to be refused in words.
    pack: Optional[str] = None


def _check_grants(role: str, allow_payroll: bool, allow_imports: bool) -> None:
    """Payroll and imports are writes on top of the role (#755): a token
    that may not write the books may not be given them."""
    if (allow_payroll or allow_imports) and role != ROLE_BOOKKEEPER:
        raise HTTPException(
            status_code=400,
            detail=(
                "Only a bookkeeper token can run payroll or imports. Make a "
                "bookkeeper token for the program that needs them."
            ),
        )


def _check_privacy(hide_donor_identity: bool, allow_backups: bool) -> None:
    """A backup is the whole company file: a token that hides donor identity
    does not make one (#1969)."""
    if hide_donor_identity and allow_backups:
        raise HTTPException(status_code=400, detail=BACKUPS_REFUSAL)


def _words(p: Pack) -> str:
    """The pack's token, for a refusal: "Accountant, with Can read tax
    forms"."""
    boxes = " and ".join(PERMISSION_WORDS[name] for name in p.permissions)
    return ROLE_WORDS[p.role] + (f", with {boxes}" if boxes else "")


def _check_pack_grants(p: Pack, payload) -> None:
    """Any permission the request names is as the pack has it. One it leaves
    out is the pack's; one named otherwise is refused, not overruled."""
    for name in PERMISSION_WORDS:
        given = getattr(payload, name) if name in payload.model_fields_set else None
        if given is not None and given != (name in p.permissions):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"A token limited to the {p.title} pack has the pack's own "
                    f"role and permissions ({_words(p)}). "
                    f"{PERMISSION_WORDS[name]} can't be turned "
                    f"{'on' if given else 'off'} for it."
                ),
            )


def _pack_for(payload: TokenCreate) -> Pack:
    """The pack a new token asks to be limited to, or a refusal: no such
    pack, or a role or permission that is not the pack's."""
    p = pack(payload.pack)
    if p is None:
        raise HTTPException(
            status_code=400,
            detail="There is no such pack. GET /api/packs lists the packs.",
        )
    if payload.role is not None and payload.role != p.role:
        raise HTTPException(
            status_code=400,
            detail=(
                f"A token limited to the {p.title} pack has the pack's own role "
                f"and permissions ({_words(p)}). Leave the role out, or give "
                f"that one."
            ),
        )
    _check_pack_grants(p, payload)
    return p


def issue_token(
    db: Session,
    *,
    label: str,
    role: str,
    created_by: str,
    allow_backups: bool = False,
    allow_payroll: bool = False,
    allow_imports: bool = False,
    allow_tax_forms: bool = False,
    hide_donor_identity: bool = False,
    limited_to: Optional[str] = None,
) -> tuple:
    """Make and keep one token: (the row, the secret). The one way a token
    is made, for Settings, API Tokens and for Connect to AI assistant (#1087); the
    caller has checked the label is free and the role is not admin."""
    secret = generate_token()
    row = ApiToken(
        label=label,
        token_hash=hash_token(secret),
        token_hint=secret[:10],
        role=role,
        is_active=True,
        allow_backups=allow_backups,
        allow_payroll=allow_payroll,
        allow_imports=allow_imports,
        allow_tax_forms=allow_tax_forms,
        hide_donor_identity=hide_donor_identity,
        pack=limited_to,
        created_by=created_by,
    )
    db.add(row)
    db.commit()
    return row, secret


@router.get("")
def list_tokens(request: Request, db: Session = Depends(get_db)):
    _require_admin(request)
    return [_out(t, db) for t in db.query(ApiToken).order_by(ApiToken.id).all()]


@router.post("", status_code=201)
def create_token(payload: TokenCreate, request: Request, db: Session = Depends(get_db)):
    _require_admin(request)
    label = payload.label.strip()
    limit = _pack_for(payload) if payload.pack is not None else None
    if limit is not None:
        # the pack's own role and permissions, whichever the request left out
        payload.role = limit.role
        for name in PERMISSION_WORDS:
            setattr(payload, name, name in limit.permissions)
    if payload.role is None:
        # as any field left out is answered: a 422 that names it
        raise RequestValidationError(
            [
                {
                    "type": "missing",
                    "loc": ("body", "role"),
                    "msg": "Field required",
                    "input": payload.model_dump(exclude_unset=True),
                }
            ]
        )
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    if looks_like_link_label(label):
        raise HTTPException(status_code=400, detail=LINK_LABEL_TAKEN)
    if payload.role == ROLE_ADMIN:
        # A token is a program, not a person. Roles are its only scope
        # (#434), and the one that reaches settings, closing dates and
        # company files stays with a signed-in administrator. Tokens
        # made as admin before 2.29.0 are refused at the door (#659) and
        # flagged under Settings, API Tokens until revoked.
        raise HTTPException(
            status_code=400,
            detail=(
                "An API token cannot be an administrator. Choose bookkeeper, "
                "accountant or read-only; settings, users and tokens stay with "
                "a signed-in administrator."
            ),
        )
    _check_grants(payload.role, payload.allow_payroll, payload.allow_imports)
    _check_privacy(payload.hide_donor_identity, payload.allow_backups)
    if db.query(ApiToken).filter(ApiToken.label == label).first():
        raise HTTPException(status_code=409, detail="Label already exists")
    row, secret = issue_token(
        db,
        label=label,
        role=payload.role,
        created_by=request.session.get("username") or "operator",
        allow_backups=payload.allow_backups,
        allow_payroll=payload.allow_payroll,
        allow_imports=payload.allow_imports,
        allow_tax_forms=payload.allow_tax_forms,
        hide_donor_identity=payload.hide_donor_identity,
        limited_to=limit.key if limit else None,
    )
    out = _out(row, db)
    # The one and only time the secret leaves the server.
    out["token"] = secret
    return out


@router.put("/{token_id}")
def update_token(
    token_id: int, payload: TokenUpdate, request: Request, db: Session = Depends(get_db)
):
    _require_admin(request)
    row = db.query(ApiToken).filter(ApiToken.id == token_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Token not found")
    if payload.is_active and not row.is_active:
        # Revoking is final (#434): the secret may sit in a config file, a
        # log or a leaked repo, and switching it back on would revive
        # whatever holds it. A program that still needs in gets a new token.
        raise HTTPException(
            status_code=409,
            detail=(
                f'The API token "{row.label}" was revoked, and a revoked token '
                "stays revoked. Create a new token for the program that needs one."
            ),
        )
    if "pack" in payload.model_fields_set:
        raise HTTPException(status_code=400, detail=PACK_KEPT)
    if row.pack is not None:
        limit = pack(row.pack)
        if limit is not None:
            _check_pack_grants(limit, payload)
        elif any(getattr(payload, name) for name in PERMISSION_WORDS):
            raise HTTPException(
                status_code=400,
                detail=(
                    "This token is limited to a pack this version of SlowBooks "
                    "Pro does not have. Revoke it and make a new one."
                ),
            )
    if payload.label is not None:
        label = payload.label.strip()
        if label != row.label and is_link_label(row.label):
            raise HTTPException(status_code=400, detail=LINK_LABEL_LOCKED)
        if label != row.label and looks_like_link_label(label):
            raise HTTPException(status_code=400, detail=LINK_LABEL_TAKEN)
        if is_ai_label(row.label) and not is_ai_label(label):
            raise HTTPException(status_code=400, detail=AI_LABEL_KEPT)
        clash = (
            db.query(ApiToken)
            .filter(ApiToken.label == label, ApiToken.id != token_id)
            .first()
        )
        if clash:
            raise HTTPException(status_code=409, detail="Label already exists")
        row.label = label
    if payload.is_active is False:
        row.is_active = False
    # as the token would stand after this change
    _check_privacy(
        (
            row.hide_donor_identity
            if payload.hide_donor_identity is None
            else payload.hide_donor_identity
        ),
        row.allow_backups if payload.allow_backups is None else payload.allow_backups,
    )
    if payload.hide_donor_identity is not None:
        row.hide_donor_identity = payload.hide_donor_identity
    if payload.allow_backups is not None:
        row.allow_backups = payload.allow_backups
    _check_grants(row.role, bool(payload.allow_payroll), bool(payload.allow_imports))
    if payload.allow_payroll is not None:
        row.allow_payroll = payload.allow_payroll
    if payload.allow_imports is not None:
        row.allow_imports = payload.allow_imports
    if payload.allow_tax_forms is not None:
        row.allow_tax_forms = payload.allow_tax_forms
    db.commit()
    return _out(row, db)
