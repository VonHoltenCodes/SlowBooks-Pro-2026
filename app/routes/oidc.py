"""Interactive OIDC sign-in for a single HTTPS company."""

import secrets
from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.responses import RedirectResponse
from app.database import get_db
from app.routes import auth
from app.services import (
    oidc,
    oidc_client as client,
    oidc_state as state,
    served_companies,
)
from app.services.rate_limit import limiter

router = APIRouter(prefix="/api/auth/oidc", tags=["auth"])
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


def ready(db):
    cfg = oidc.settings()
    if not cfg or served_companies.enabled():
        raise HTTPException(404)
    if auth.restore_under_way():
        auth._wait_for_the_restore()
    if not auth.password_is_set(db):
        raise HTTPException(409, "Finish local setup first")
    return cfg


@router.get("/login")
@limiter.limit("10/minute")
def login(request: Request, db=Depends(get_db)):
    cfg = ready(db)
    response = RedirectResponse("/", 303, headers=HEADERS)
    token = secrets.token_urlsafe(32)
    digest, nonce, verifier = state.proofs(cfg, token, state.bind(response))
    try:
        response.headers["location"] = client.authorize(
            cfg, client.discover(cfg), token, nonce, verifier
        )
    except Exception:
        raise HTTPException(
            503, "Sign-in provider unavailable", headers=HEADERS
        ) from None
    state.save(db, digest)
    return response
