"""Append-only provenance at the application boundary; not physical WORM."""

import hashlib

from fastapi import HTTPException
from fastapi.responses import Response

from app.models.audit_evidence import AuditEvidence
from app.models.attachments import Attachment
from app.services.audit import _actor, log_event
from app.services.request_utils import content_disposition

PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
FINANCIAL_TYPES = {
    "invoice",
    "bill",
    "expense",
    "bank_entry",
    "payment",
    "bill_payment",
    "cc_charge",
    "journal_entry",
    "sales_receipt",
    "check_image",
    "agent_check_image",
}


def retain(db, attachment, *, legacy=False):
    """Protect originals at attach time, or on removal of a pre-upgrade photo."""
    row = attachment.stored_file
    if (
        attachment.employee_id is not None
        or attachment.entity_type not in FINANCIAL_TYPES
        or attachment.mime_type not in PHOTO_TYPES
        or row is None
        or row.missing
        or row.from_shared_folder
        or not row.sha256
    ):
        return None
    existing = db.query(AuditEvidence).filter_by(stored_file_id=row.id).first()
    if existing:
        return existing
    record = AuditEvidence(
        stored_file_id=row.id,
        attachment_id=attachment.id,
        entity_type=attachment.entity_type,
        entity_id=attachment.entity_id,
        filename=attachment.filename,
        mime_type=attachment.mime_type,
        sha256=row.sha256,
        size=row.size,
        uploaded_at=attachment.uploaded_at,
        actor="unknown (pre-upgrade)" if legacy else _actor(db),
    )
    db.add(record)
    db.flush()
    return record


def removal(db, attachment, record):
    log_event(
        db,
        "audit_evidence",
        record.id,
        "UPDATE",
        new_values={
            "event": "removed_from_active_record",
            "entity_type": attachment.entity_type,
            "entity_id": attachment.entity_id,
            "attachment_id": attachment.id,
            "sha256": record.sha256,
        },
    )


def describe(db, record):
    active = (
        db.query(Attachment).filter_by(stored_file_id=record.stored_file_id).first()
    )
    return {
        "id": record.id,
        "attachment_id": record.attachment_id,
        "entity_type": record.entity_type,
        "entity_id": record.entity_id,
        "filename": record.filename,
        "mime_type": record.mime_type,
        "sha256": record.sha256,
        "size": record.size,
        "actor": record.actor,
        "uploaded_at": record.uploaded_at,
        "recorded_at": record.recorded_at,
        "active": active is not None,
        "active_entity_type": active.entity_type if active else None,
        "active_entity_id": active.entity_id if active else None,
    }


def download(db, record):
    from app.services.file_store import read_data, SERVED_FILE_CSP

    data = read_data(db, record.stored_file_id)
    if (
        data is None
        or hashlib.sha256(data).hexdigest() != record.sha256
        or len(data) != record.size
    ):
        raise HTTPException(409, "Retained evidence failed its integrity check.")
    return Response(
        content=data,
        media_type=record.mime_type,
        headers={
            "Content-Disposition": content_disposition(record.filename, "attachment"),
            "Content-Security-Policy": SERVED_FILE_CSP,
            "Cache-Control": "private, no-store",
        },
    )
