"""Transactional device enrollment. A grant is not itself an API token."""

import re
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from app.database import begin_write
from app.models.api_tokens import ApiToken
from app.models.mobile_pairing import MobilePairing
from app.models.users import ROLE_READONLY
from app.services.auth import restore_mark
from app.services.api_token_service import (
    generate_token,
    hash_token,
    _maker_still_admin,
)

TTL = timedelta(minutes=5)
_CODE = re.compile(r"sbpair_[A-Za-z0-9_-]{43}\Z")


def now():
    # SQLite stores naive UTC; keep both supported DBs on the same contract.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def https_origin(value):
    """Dedicated TLS origin, no path, credentials, query or fragments."""
    try:
        u = urlsplit(value)
        host = u.hostname
        port = u.port
        if (
            u.scheme != "https"
            or not host
            or u.username is not None
            or u.password is not None
            or u.path not in ("", "/")
            or u.query
            or u.fragment
            or not 0 < (port if port is not None else 443) <= 65535
            or any(ord(c) < 33 or ord(c) > 126 for c in value)
            or u.netloc.endswith(":")
            or "?" in value
            or "#" in value
            or "\\" in value
            or "%" in u.netloc
        ):
            raise ValueError
        authority = f"[{host}]" if ":" in host else host
        return f"https://{authority}" + (
            f":{port}" if port is not None and port != 443 else ""
        )
    except (ValueError, AttributeError):
        raise ValueError("Use a trusted HTTPS server origin") from None


def validate_company(value):
    if (
        len(value) > 512
        or value != value.strip()
        or any(ord(c) < 32 or ord(c) > 126 for c in value)
        or "/" in value
        or "\\" in value
        or (value and not value.lower().endswith(".db"))
    ):
        raise ValueError("Unsupported company filename")


def create_grant(db, device_name, company, origin, maker):
    validate_company(company)
    origin = https_origin(origin)
    device_name = device_name.strip()
    if (
        not device_name
        or len(device_name) > 60
        or any(ord(c) < 32 for c in device_name)
    ):
        raise ValueError("Invalid device name")
    stamp = now()
    code = "sbpair_" + secrets.token_urlsafe(32)
    row = MobilePairing(
        id=secrets.token_hex(16),
        token_hash=hash_token(code),
        device_name=device_name,
        company_file=company,
        origin=origin,
        restore_mark=restore_mark(db),
        created_by=maker,
        created_at=stamp,
        expires_at=stamp + TTL,
    )
    db.add(row)
    db.commit()
    return row, code


def redeem(db, code, company, origin):
    """Return (device, secret) once, or None. Both writes commit together.

    SELECT FOR UPDATE serializes PostgreSQL consumers; SQLite takes its
    database write lock before reading. No token is committed on a partial
    failure. Never call issue_token(), which commits independently.
    """
    if not _CODE.fullmatch(code):
        return None
    begin_write(db)
    row = (
        db.query(MobilePairing)
        .filter_by(token_hash=hash_token(code), company_file=company, origin=origin)
        .with_for_update()
        .one_or_none()
    )
    stamp = now()
    if (
        row is None
        or row.revoked_at is not None
        or row.consumed_at is not None
        or row.expires_at <= stamp
        or row.restore_mark != restore_mark(db)
        or not _maker_still_admin(db, row.created_by)
    ):
        db.rollback()
        return None
    secret = generate_token()
    token = ApiToken(
        label="Mobile device " + row.id,
        token_hash=hash_token(secret),
        token_hint=secret[:10],
        role=ROLE_READONLY,
        is_active=True,
        allow_backups=False,
        allow_payroll=False,
        allow_imports=False,
        allow_tax_forms=False,
        created_by=row.created_by,
    )
    db.info["acting_username"] = "mobile-pairing:" + row.id
    db.add(token)
    db.flush()
    row.token_id = token.id
    row.consumed_at = stamp
    db.commit()
    return row, secret


def revoke(db, pairing_id, company):
    begin_write(db)
    row = (
        db.query(MobilePairing)
        .filter_by(id=pairing_id, company_file=company)
        .with_for_update()
        .one_or_none()
    )
    if row is None:
        db.rollback()
        return None
    if row.revoked_at is None:
        row.revoked_at = now()
    if row.token_id is not None:
        token = (
            db.query(ApiToken)
            .filter_by(id=row.token_id)
            .with_for_update()
            .one_or_none()
        )
        if token is not None:
            token.is_active = False
    db.commit()
    return row


def status(db, row):
    if row.revoked_at is not None or row.restore_mark != restore_mark(db):
        return "revoked"
    if row.token_id is not None:
        token = db.get(ApiToken, row.token_id)
        return "active" if token is not None and token.is_active else "revoked"
    return "expired" if row.expires_at <= now() else "pending"


def paired_token_refused(db, token):
    """A restored or moved company cannot silently resurrect device access."""
    from app.services import served_companies
    from app.services.auth import restore_under_way

    row = db.query(MobilePairing).filter_by(token_id=token.id).one_or_none()
    return row is not None and (
        row.revoked_at is not None
        or row.company_file != (served_companies.current_file() or "")
        or row.restore_mark != restore_mark(db)
        or restore_under_way()
        or token.role != ROLE_READONLY
        or any(
            (
                token.allow_backups,
                token.allow_payroll,
                token.allow_imports,
                token.allow_tax_forms,
            )
        )
    )
