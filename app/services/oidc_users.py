"""Only verified ID token claims reach this module."""

import hashlib
import re
from sqlalchemy.exc import IntegrityError
from app.models.users import User


def find_identity(db, issuer, subject):
    return (
        db.query(User)
        .filter_by(auth_source="oidc", oidc_issuer=issuer, oidc_subject=subject)
        .with_for_update()
        .one_or_none()
    )


def username(db, issuer, claims):
    candidate = str(claims.get("preferred_username", "")).lower()
    if (
        re.fullmatch("[a-z0-9][a-z0-9._-]{2,49}", candidate)
        and not db.query(User.id).filter_by(username=candidate).first()
    ):
        return candidate
    digest = hashlib.sha256((issuer + "\0" + claims["sub"]).encode()).hexdigest()
    return "sso-" + digest[:32]


def provision(db, issuer, claims, role):
    name = username(db, issuer, claims)
    user = User(
        username=name,
        display_name=str(claims.get("name") or name)[:200],
        auth_source="oidc",
        oidc_issuer=issuer,
        oidc_subject=claims["sub"],
        role=role,
        password_hash="!",
    )
    db.info["acting_username"] = name
    try:
        db.add(user)
        db.flush()
        return user
    except IntegrityError:
        # Another worker may have won the first-login race.
        db.rollback()
        existing = find_identity(db, issuer, claims["sub"])
        if existing is None:
            raise
        return existing


def synchronize(db, user, role):
    from app.services.auth import bump_session_version

    db.info["acting_username"] = user.username
    if user.role != role:
        bump_session_version(user)
        if role:
            user.role = role
        db.flush()
