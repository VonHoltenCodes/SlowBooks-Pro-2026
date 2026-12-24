"""Check evidence stored in the existing, company-local attachment store."""

import hashlib
import io

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.attachments import Attachment
from app.models.stored_files import StoredFile
from app.services import file_store
from app.services.audit import log_event

POSTED = "check_image"
PENDING = "agent_check_image"
MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 32_000_000
_FORMATS = {
    "JPEG": ("image/jpeg", "jpg"),
    "PNG": ("image/png", "png"),
    "WEBP": ("image/webp", "webp"),
}


def read(file):
    """Validate the actual raster, not a supplied extension or MIME label."""
    from PIL import Image

    try:
        data = file.file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Check image exceeds 15 MiB.")
        with Image.open(io.BytesIO(data)) as image:
            fmt = _FORMATS.get(image.format)
            if not fmt or image.width * image.height > MAX_PIXELS:
                raise HTTPException(
                    422, "Use a JPEG, PNG or WebP check image up to 32 megapixels."
                )
            if getattr(image, "is_animated", False):
                raise HTTPException(422, "Use a still image of the check.")
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "The check image is unsupported or damaged.") from exc
    finally:
        file.file.close()
    return data, fmt


def rows(db, entity_type, entity_id):
    return db.query(Attachment).filter(
        Attachment.entity_type == entity_type,
        Attachment.entity_id == entity_id,
        Attachment.employee_id.is_(None),
    )


def metadata(attachment):
    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "mime_type": attachment.mime_type,
        "file_size": attachment.file_size,
        "sha256": attachment.stored_file.sha256,
        "item_index": (
            int(attachment.doc_category) if attachment.entity_type == PENDING else None
        ),
    }


def save(db: Session, entity_type, entity_id, data, fmt, *, index=None):
    """Deduplicate exact bytes on the same record/item. Caller holds record lock."""
    digest = hashlib.sha256(data).hexdigest()
    category = str(index) if index is not None else None
    existing = (
        rows(db, entity_type, entity_id)
        .filter(
            Attachment.doc_category == category,
            Attachment.stored_file.has(StoredFile.sha256 == digest),
        )
        .first()
    )
    if existing:
        return existing
    if rows(db, entity_type, entity_id).count() >= 100:
        raise HTTPException(422, "This record has reached the 100-check-image limit.")
    mime, ext = fmt
    attachment = file_store.add_attachment(
        db,
        entity_type=entity_type,
        entity_id=entity_id,
        filename=f"check-{digest[:16]}.{ext}",
        content_type=mime,
        data=data,
        doc_category=category,
    )
    log_event(
        db,
        "check_images",
        attachment.id,
        "INSERT",
        new_values={
            "entity_type": entity_type,
            "entity_id": entity_id,
            "item_index": index,
            "sha256": digest,
        },
    )
    return attachment


def link_approved(db, submission_id, results):
    """Move each approved proposal's image to its posted ledger transaction.

    The bytes and their SHA-256 stay exactly the same; the audit log records
    the old proposal/item and new transaction. Nothing happens on a refused
    batch because this runs before its one commit.
    """
    for attachment in rows(db, PENDING, submission_id).all():
        index = int(attachment.doc_category)
        result = results[index]
        transaction_id = result.get("transaction_id", result["id"])
        attachment.entity_type = POSTED
        attachment.entity_id = transaction_id
        attachment.doc_category = None
        log_event(
            db,
            "check_images",
            attachment.id,
            "UPDATE",
            old_values={"submission_id": submission_id, "item_index": index},
            new_values={
                "transaction_id": transaction_id,
                "sha256": attachment.stored_file.sha256,
            },
        )
