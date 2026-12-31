"""Durable receipt claims in each company, with slots shared by all companies."""

import os
import threading
from contextlib import contextmanager

from app.models.stored_files import KIND_RECEIPT_SCAN, StoredFile
from app.services.company_service import data_dir
from app.services.process_locks import _open_lock, _try_lock, _unlock

MAX_SCANS = max(1, int(os.getenv("SLOWBOOKS_RECEIPT_SCANS", "2")))
_local = [threading.Lock() for _ in range(MAX_SCANS)]


def owner(request):
    principal = getattr(request.state, "token_principal", None)
    if principal:
        return principal["username"]
    # Like preferences, a single-password company has one operator.
    return f"user:{request.session.get('user_id') or 0}"


@contextmanager
def slot(number):
    """Never wait with a database transaction or a worker thread occupied."""
    local = _local[number] if 0 <= number < MAX_SCANS else None
    if local and not local.acquire(blocking=False):
        yield False
        return
    try:
        fd = _open_lock(data_dir() / f"receipt-scan-{number}.lock")
        if not _try_lock(fd):
            os.close(fd)
            yield False
            return
        try:
            yield True
        finally:
            _unlock(fd)
    finally:
        if local:
            local.release()


def _scan(db, intake_id):
    return db.query(StoredFile).filter_by(kind=KIND_RECEIPT_SCAN, token=intake_id)


def recover(db, row):
    """The reading process holds its slot through the final commit. A free
    slot with a scanning row means it died. Never guess from elapsed time."""
    if row.scan_state != "scanning":
        return
    number = row.scan_slot
    with slot(number) as free:
        if free:
            _scan(db, row.token).filter_by(
                scan_state="scanning", scan_slot=number
            ).update({"scan_state": "failed", "scan_slot": None})
            db.commit()
            db.refresh(row)


def read(db, intake_id, number, recognize):
    """The guarded update wins the upload even when two processes saw it waiting."""
    scan = _scan(db, intake_id)
    claimed = scan.filter_by(scan_state="waiting").update(
        {"scan_state": "scanning", "scan_slot": number}
    )
    db.commit()
    if not claimed:
        return None
    result = None
    try:
        row = scan.one()
        data, mime = row.data, row.content_type
        db.commit()
        result = recognize(db, data, intake_id, mime)
        return result
    finally:
        db.rollback()
        ok = result is not None and result.ocr_available
        scan.filter_by(scan_state="scanning", scan_slot=number).update(
            {
                "scan_state": "read" if ok else "failed",
                "scan_slot": None,
                "scan_result": result.model_dump_json().encode("utf-8") if ok else None,
            }
        )
        db.commit()
