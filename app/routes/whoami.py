# ============================================================================
# Who am I — the company, role and token behind a request.
#
# A program holding tokens for several companies asks this before it keeps
# one, to be sure which company's books the token opens and under which
# role. It needs a sign-in or a token like any other read: it sits outside
# /api/auth/, which answers for anyone, so a token that matches nothing is
# refused here rather than described.
# ============================================================================

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._roles import current_role
from app.services import donor_privacy, served_companies
from app.services.api_packs import pack
from app.services.settings_service import get_setting_raw

router = APIRouter(prefix="/api/whoami", tags=["whoami"])


@router.get("")
def whoami(request: Request, db: Session = Depends(get_db)):
    """{"company_file", "company_name", "role", "label", "ends_with_maker",
    "pack", "pack_title", "hide_donor_identity"}:
    the company file this request works in ("" for a database that is not a
    file, as on PostgreSQL), its name, the role the request carries, the
    token's label (null for a signed-in person), and whether the token stops
    working when the administrator who made it is no longer one here (an AI
    assistant's token does; false for a signed-in person), and the key and
    title of the API pack the token is limited to (null for a token with
    none, and for a signed-in person)."""
    principal = getattr(request.state, "token_principal", None)
    limit = pack(principal.get("pack")) if principal else None
    return {
        "company_file": served_companies.current_file() or "",
        "company_name": get_setting_raw(db, "company_name") or "",
        "role": current_role(request),
        "label": principal.get("label") if principal else None,
        "ends_with_maker": bool(principal and principal.get("ends_with_maker")),
        "pack": limit.key if limit else None,
        "pack_title": limit.title if limit else None,
        # donor and customer records are refused, and names are numbered
        # everywhere else (#1969): on a token, or on a Read-only user
        "hide_donor_identity": donor_privacy.hidden(),
    }
