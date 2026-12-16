"""Interactive OIDC sign-in for a single HTTPS company."""

import secrets
import logging
import time
from app.services import oidc_users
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


@router.get("/callback")
@limiter.limit("10/minute")
def callback(request: Request, db=Depends(get_db)):
    cfg = ready(db)
    params = request.query_params
    try:
        digest, nonce, verifier = state.proofs(
            cfg, params.get("state"), request.cookies.get(state.COOKIE)
        )
        if not state.consume(db, digest) or "error" in params or not params.get("code"):
            raise ValueError("Invalid transaction")
        meta = client.discover(cfg)
        tokens = client.exchange(cfg, meta, params["code"], verifier)
        claims = client.verify(cfg, meta, tokens, nonce)
    except Exception:
        auth._record_login_attempt(db, request, False)
        raise HTTPException(
            401, "SSO failed. Return to sign-in and retry.", headers=HEADERS
        ) from None
    ready(db)
    from app.services.auth import ensure_admin_user

    ensure_admin_user(db)
    user = oidc_users.sign_in(db, cfg, claims)
    auth._record_login_attempt(db, request, user is not None)
    if not user:
        raise HTTPException(
            403, "SSO access denied. Contact your administrator.", headers=HEADERS
        )
    auth.start_session(request, user)
    request.session.update(oidc_started=int(time.time()), oidc_issuer=cfg.issuer)
    response = RedirectResponse("/", 303, headers=HEADERS)
    response.delete_cookie(
        state.COOKIE, path="/", secure=True, httponly=True, samesite="lax"
    )
    return response


def redact_callback(record):
    # Uvicorn's third access-log argument includes the query string.
    args = record.args
    if isinstance(args, tuple) and len(args) == 5 and isinstance(args[2], str):
        path = args[2].partition("?")[0]
        if path.endswith("/api/auth/oidc/callback"):
            record.args = (*args[:2], path, *args[3:])
    return True


logging.getLogger("uvicorn.access").addFilter(redact_callback)
