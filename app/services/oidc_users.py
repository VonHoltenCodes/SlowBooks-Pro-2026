"""Only verified ID token claims reach this module."""

import hashlib
import re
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
