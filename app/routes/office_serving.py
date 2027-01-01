# ============================================================================
# Serve this office from this computer (#1961, stage 4): Settings, Users and
# security, Serve the office; and the first-run screen's "several people".
#
#   GET  /api/server-edition/office        any signed-in person: what this
#                                          install can do, in words
#   POST /api/server-edition/office/serve  an administrator signed in, in the
#                                          desktop app's own window on
#                                          Windows: the audit line, and a
#                                          two-minute ticket for the window
#   POST /api/server-edition/office/stop   an administrator signed in to a
#                                          served copy: the audit line, and
#                                          where stopping is finished
#
# The server never runs the script. It cannot: Windows' permission prompt
# belongs to the person's own session, which the window's process is in and
# a served copy (running as SYSTEM, before anyone signs in) is not. So Serve
# answers with a ticket that the window's page hands to the launcher
# (window.pywebview.api.serve_office), which checks it and asks Windows. The
# ticket is keyed with this run's window secret (app/services/desktop_window):
# a browser, Docker, a source run and a served copy have none, so they are
# refused here, and no request value is part of it.
#
# The gate (app.main) refuses every API token under /api/server-edition, the
# AI assistant's included, and holds the writes to an administrator; each
# route checks again. A request from another website carries no session (the
# session cookie is SameSite=Strict), as for every other write.
# ============================================================================

import os
import socket
import sys

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._roles import is_admin
from app.services import desktop_window
from app.services import office_serving as serving
from app.services.audit import log_event
from app.services.rate_limit import limiter

router = APIRouter(prefix="/api/server-edition", tags=["server-edition"])

AUDIT_TABLE = "office_serving"


def _signed_in_admin(request: Request) -> bool:
    """An administrator signed in themselves: never an API token, the AI
    assistant's included, whatever role it carries."""
    if getattr(getattr(request, "state", None), "token_principal", None):
        return False
    return is_admin(request)


def _desktop() -> bool:
    return os.environ.get("SLOWBOOKS_DESKTOP") == "1"


def _served() -> bool:
    return os.environ.get("SLOWBOOKS_SERVER_MODE") == "1"


def _office_host() -> bool:
    """Served by the startup task the install script registers (the launcher
    names it), not a quick trial started by hand."""
    return _served() and os.environ.get("SLOWBOOKS_OFFICE_HOST") == "1"


def _state(request: Request) -> dict:
    return serving.describe(
        platform=sys.platform,
        desktop=_desktop(),
        served=_served(),
        host=_office_host(),
        window=desktop_window.has_secret(),
        admin=_signed_in_admin(request),
    )


def _audit(db: Session, request: Request, action: str, words: str) -> None:
    log_event(
        db,
        table_name=AUDIT_TABLE,
        record_id=0,
        action=action,
        new_values={"what": words},
        source="admin",
        username=request.session.get("username") or "operator",
    )
    db.commit()


@router.get("/office")
def office_state(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail="An API token cannot reach this.")
    return _state(request)


@router.post("/office/serve")
@limiter.limit("5/minute")
def serve_office(request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    if not _signed_in_admin(request):
        raise HTTPException(status_code=403, detail=serving.ONLY_ADMIN)
    state = _state(request)
    if not state["can_start"]:
        raise HTTPException(status_code=409, detail=state["message"])
    ticket = serving.make_ticket(serving.ACTION_SERVE, desktop_window.secret())
    _audit(
        db,
        request,
        "SERVE",
        "Asked to serve the office from this computer; Windows asks for "
        "permission next",
    )
    return {"ticket": ticket, "seconds": serving.TICKET_SECONDS}


@router.post("/office/stop")
@limiter.limit("5/minute")
def stop_serving_office(
    request: Request, response: Response, db: Session = Depends(get_db)
):
    response.headers["Cache-Control"] = "no-store"
    if not _signed_in_admin(request):
        raise HTTPException(status_code=403, detail=serving.ONLY_ADMIN)
    if not _office_host():
        raise HTTPException(
            status_code=409,
            detail=serving.TRIAL_SERVING if _served() else serving.NOT_SERVING,
        )
    _audit(
        db,
        request,
        "STOP",
        "Asked to stop serving the office; it is finished on the serving "
        "computer, where Windows asks for permission",
    )
    host = socket.gethostname()
    return {
        "host": host,
        "steps": [
            f"Go to the computer that serves the office ({host}).",
            "Open SlowBooks Pro from the Start menu there.",
            'Choose "Stop serving the office". Windows asks for permission once.',
        ],
        "notes": list(serving.WHAT_STOPPING_DOES[:3]),
    }
