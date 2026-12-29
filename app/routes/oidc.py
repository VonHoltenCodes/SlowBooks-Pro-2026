"""Interactive OIDC sign-in for a single HTTPS company."""

import secrets
import logging
import time
from app.services import oidc_users
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import RedirectResponse
from app.database import get_db
from app.routes import auth
from app.services import (
    oidc,
    oidc_client as client,
    oidc_state as state,
    served_companies,
)
from app.services.auth import sign_in_refusal
from app.services.rate_limit import limiter

router = APIRouter(prefix="/api/auth/oidc", tags=["auth"])
logger = logging.getLogger(__name__)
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


def back_to_sign_in(reason):
    """These routes are followed by the browser itself, so a refusal lands on
    the sign-in screen, which has the sentence for each reason (auth.js). The
    address carries the reason's name only, never text to show."""
    return RedirectResponse("/?sso=" + reason, 303, headers=HEADERS)


def note_failure(stage, exc=None):
    """For the operator: where it stopped and the kind of error. Never the
    error's own text, which can carry a code, a token or claims."""
    logger.warning(
        "Single sign-on stopped at %s: %s",
        stage,
        type(exc).__name__ if exc is not None else "refused",
    )


def ready_or_restoring(db):
    """The configuration, or None while a backup is being restored."""
    try:
        return ready(db)
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        return None


def may_start(request):
    """Only a person at this app's own page, not signed in, starts a sign-in:
    finishing one replaces the browser's session. A link on another site is
    told by the browser's Sec-Fetch-Site header as well as by the session,
    since the session cookie (SameSite=Strict) does not come with it."""
    if request.headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        return False
    session = request.session
    return session.get("authenticated") is not True or bool(sign_in_refusal(session))


@router.get("/login")
@limiter.limit("10/minute")
def login(request: Request, db=Depends(get_db)):
    cfg = ready_or_restoring(db)
    if cfg is None:
        return back_to_sign_in("restoring")
    if not may_start(request):
        return RedirectResponse("/", 303, headers=HEADERS)
    response = RedirectResponse("/", 303, headers=HEADERS)
    token = secrets.token_urlsafe(32)
    digest, nonce, verifier = state.proofs(cfg, token, state.bind(response))
    try:
        response.headers["location"] = client.authorize(
            cfg, client.discover(cfg), token, nonce, verifier
        )
    except Exception as exc:
        note_failure("discovery", exc)
        return back_to_sign_in("unavailable")
    state.save(db, digest)
    return response


@router.get("/callback")
@limiter.limit("10/minute")
def callback(request: Request, db=Depends(get_db)):
    cfg = ready_or_restoring(db)
    if cfg is None:
        return back_to_sign_in("restoring")
    params = request.query_params

    def failed(stage, exc=None, reason="failed"):
        note_failure(stage, exc)
        auth._record_login_attempt(db, request, False)
        return back_to_sign_in(reason)

    try:
        digest, nonce, verifier = state.proofs(
            cfg, params.get("state"), request.cookies.get(state.COOKIE)
        )
    except ValueError as exc:
        return failed("browser check", exc)
    # Outside any catch: the books failing to answer is a server error.
    if not state.consume(db, digest):
        return failed("browser check")
    if "error" in params or not params.get("code"):
        return failed("the provider's answer")

    # Nothing from here to the claims touches the books, so whatever goes
    # wrong is between this server and the provider.
    stage, reason = "discovery", "unavailable"
    try:
        meta = client.discover(cfg)
        stage, reason = "token exchange", "failed"
        tokens = client.exchange(cfg, meta, params["code"], verifier)
        stage = "ID-token check"
        claims = client.verify(cfg, meta, tokens, nonce)
    except Exception as exc:
        return failed(stage, exc, reason)

    if ready_or_restoring(db) is None:
        return back_to_sign_in("restoring")
    from app.services.auth import ensure_admin_user

    ensure_admin_user(db)
    try:
        user = oidc_users.sign_in(db, cfg, claims)
    except Exception as exc:
        note_failure("user lookup", exc)
        if isinstance(exc, SQLAlchemyError):
            # still a 500, but not the driver's own text: it carries the
            # statement's values, which here are the person's claims
            raise HTTPException(
                500, "The books could not be read. Try again.", headers=HEADERS
            ) from None
        raise
    if not user:
        return failed("the person's role", reason="denied")
    auth._record_login_attempt(db, request, True)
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
