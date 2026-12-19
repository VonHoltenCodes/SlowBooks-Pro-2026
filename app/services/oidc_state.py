import hashlib
import secrets
import time
from app.models.auth import OIDCLogin

TTL = 300


def save(db, digest):
    now = int(time.time())
    db.query(OIDCLogin).filter(OIDCLogin.expires <= now).delete()
    db.add(OIDCLogin(digest=digest, expires=now + TTL))
    db.commit()


def consume(db, digest):
    count = (
        db.query(OIDCLogin)
        .filter(OIDCLogin.digest == digest, OIDCLogin.expires > int(time.time()))
        .delete()
    )
    db.commit()
    return count == 1


COOKIE = "__Host-slowbooks-oidc"


def bind(response):
    browser = secrets.token_urlsafe(48)
    response.set_cookie(
        COOKIE,
        browser,
        path="/",
        max_age=TTL,
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return browser


def proofs(cfg, state, browser):
    if not state or not browser:
        raise ValueError("Missing browser state")

    # Independent proofs from a high-entropy HttpOnly secret and public state.
    def derive(label):
        data = "\0".join(
            [label, cfg.issuer, cfg.client_id, cfg.redirect, state, browser]
        )
        return hashlib.sha256(data.encode()).hexdigest()

    return derive("transaction"), derive("nonce"), derive("verifier")
