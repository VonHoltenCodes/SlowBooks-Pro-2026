"""Only verified ID token claims reach this module."""

import hashlib
import re
from datetime import date, datetime, timezone
from app.services.oidc import mapped_role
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


def sign_in(db, config, claims):
    role = mapped_role(config, claims)
    user = find_identity(db, config.issuer, claims["sub"])
    if user is None:
        if not role:
            return None
        user = provision(db, config.issuer, claims, role)
    if not user.is_active or (user.expires_on and user.expires_on < date.today()):
        return None
    synchronize(db, user, role)
    if role:
        user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return user if role else None
