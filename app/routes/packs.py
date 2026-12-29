# ============================================================================
# API packs — what each pack holds, for a program to read (#1792).
#
# The definitions in app/services/api_packs.py, as they are in this version of
# the app. They describe the API and hold nothing of the company's, so any
# sign-in or token may read them, as it may /api/whoami; both operations are
# in every pack, so a token limited to one can read what it is limited to.
# ============================================================================

from fastapi import APIRouter, HTTPException

from app.services.api_packs import PACKS, described, pack

router = APIRouter(prefix="/api/packs", tags=["packs"])


@router.get("")
def list_packs():
    """Every API pack: its key, title and version, the role and permissions
    a token limited to it has, its operations by group, and what it leaves
    out on purpose."""
    return [described(p) for p in PACKS]


@router.get("/{key}")
def get_pack(key: str):
    """One API pack, by its key."""
    found = pack(key)
    if found is None:
        raise HTTPException(status_code=404, detail="No such pack")
    return described(found)
