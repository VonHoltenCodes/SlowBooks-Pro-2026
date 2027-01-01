"""Only verified ID token claims reach this module."""

import hashlib
import re
from datetime import date, datetime, timezone
from app.services.oidc import mapped_role
from sqlalchemy.exc import IntegrityError
from app.models.users import ROLE_BOOKKEEPER, ROLE_READONLY, User


def find_identity(db, issuer, subject):
    return (
        db.query(User)
        .filter_by(auth_source="oidc", oidc_issuer=issuer, oidc_subject=subject)
        .with_for_update()
        .one_or_none()
    )


# Names the provider may not choose. The audit log writes "operator" for a
# sign-in with no user row and "system" for the app itself, "admin" is the
# account first-run setup makes, and the rest would read as the app or its
# programs speaking.
RESERVED_USERNAMES = frozenset(
    {"admin", "administrator", "api", "operator", "slowbooks", "system", "token"}
)
FALLBACK_PREFIX = "sso-"


def fallback_username(issuer, subject):
    digest = hashlib.sha256((issuer + "\0" + subject).encode()).hexdigest()
    return FALLBACK_PREFIX + digest[:32]


def username(db, issuer, claims):
    candidate = str(claims.get("preferred_username", "")).lower()
    if (
        re.fullmatch("[a-z0-9][a-z0-9._-]{2,49}", candidate)
        and candidate not in RESERVED_USERNAMES
        # another person's fallback name, taken, would leave them with none
        and not candidate.startswith(FALLBACK_PREFIX)
        and not db.query(User.id).filter_by(username=candidate).first()
    ):
        return candidate
    return fallback_username(issuer, claims["sub"])


def provision(db, issuer, claims, role):
    fallback = fallback_username(issuer, claims["sub"])
    name = username(db, issuer, claims)
    while True:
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
            if existing is not None:
                return existing
            if name == fallback:
                raise
            # Someone else took the name since it was looked up: once more,
            # with the name only this person can have.
            name = fallback


def synchronize(db, user, role):
    """Store what the provider says now. No role is a refusal: every session
    ends, and the row keeps the least role until a sign-in succeeds, so
    nothing that asks who is an administrator here (the users list, an AI
    assistant's token) goes on counting someone the provider dropped."""
    from app.services.auth import bump_session_version

    db.info["acting_username"] = user.username
    if user.role != role:
        bump_session_version(user)
        user.role = role or ROLE_READONLY
        if user.role != ROLE_BOOKKEEPER:
            # Can run payroll (#2010) does not follow a user to another role
            user.allow_payroll = False
        db.flush()


def sign_in(db, config, claims):
    role = mapped_role(config, claims)
    user = find_identity(db, config.issuer, claims["sub"])
    if user is None:
        if not role:
            return None
        user = provision(db, config.issuer, claims, role)
    # before the refusals below: a sign-in turned off here must not come back
    # with a role the provider has since taken away
    synchronize(db, user, role)
    allowed = (
        role
        and user.is_active
        and not (user.expires_on and user.expires_on < date.today())
    )
    if allowed:
        user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return user if allowed else None
