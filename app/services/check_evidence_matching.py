"""Explainably match paid checks to the original photographed posting.

Photographs are evidence of a recorded check, not OCR assertions. Bank
account, direction and amount are enforced by the existing candidate query.
"""

import re
from datetime import date, timedelta

from app.models.attachments import Attachment
from app.models.transactions import Transaction
from app.models.stored_files import StoredFile
from app.services.audit_evidence import PHOTO_TYPES

WINDOW = 90


def _photos(db, transaction_id, *, cleared=False):
    txn = db.get(Transaction, transaction_id)
    if txn is None:
        return []
    if cleared:
        kind, entity_id = "check_image", txn.id  # #1766 cleared evidence
    elif txn.source_type == "bill_payment":
        kind, entity_id = "bill_payment", txn.source_id
    elif txn.source_type in ("expense", "bank_entry"):
        kind, entity_id = txn.source_type, txn.id
    else:
        return []
    rows = (
        db.query(Attachment)
        .join(StoredFile, Attachment.stored_file_id == StoredFile.id)
        .filter(
            Attachment.entity_type == kind,
            Attachment.entity_id == entity_id,
            Attachment.employee_id.is_(None),
            Attachment.mime_type.in_(PHOTO_TYPES),
            StoredFile.missing.is_(False),
            StoredFile.from_shared_folder.is_(False),
            StoredFile.sha256.is_not(None),
        )
        .order_by(Attachment.id)
        .all()
    )
    return [
        {"id": a.id, "filename": a.filename, "sha256": a.stored_file.sha256}
        for a in rows
    ]


def _name(s):
    return " ".join(re.findall(r"[\w]+", (s or "").casefold()))


def _number(s):
    return (s or "").strip().casefold()


def annotate(db, row, candidates):
    """Show only existing originals; a cleared image is never an original."""
    ref = _number(row.check_number)
    statement_payee = _name(row.payee)
    unknown = statement_payee in (
        "",
        "check",
        "cheque",
        "paid check",
        "check " + ref,
        "cheque " + ref,
    )
    for c in candidates:
        if row.amount >= 0:
            continue
        photos = _photos(db, c["transaction_id"])
        if not photos:
            continue
        exact = bool(ref and _number(c["reference"]) == ref)
        days = (row.date - date.fromisoformat(c["date"])).days
        payee_ok = bool(statement_payee and statement_payee == _name(c["payee"]))
        conflict = not unknown and not payee_ok
        within = 0 <= days <= WINDOW
        # A heuristic evidence score, NOT a statistical probability.
        score = 40 + 30 * exact + 10 * within + 20 * payee_ok
        c["check_evidence"] = {
            "original_photos": photos,
            "reference_matches": exact,
            "payee_matches": payee_ok,
            "payee_conflict": conflict,
            "days_to_clear": days,
            "score": score,
            "eligible": exact and within and not conflict,
        }
    exact = [c for c in candidates if ref and _number(c["reference"]) == ref]
    for c in candidates:
        evidence = c.get("check_evidence")
        if evidence:
            evidence["ambiguous"] = len(exact) != 1
            evidence["requires_review"] = not evidence["eligible"] or len(exact) != 1
    return candidates


def auto_choice(db, row, account_id, consumed):
    """Return (photo context found, unique safe candidate or None)."""
    from app.services.bank_matching import candidate_lines

    if row.amount >= 0:
        return False, None
    candidates = annotate(
        db, row, candidate_lines(db, account_id, row.amount, row.date, WINDOW)
    )
    photos = [c for c in candidates if c.get("check_evidence")]
    if not photos:
        return False, None
    eligible = [
        c
        for c in photos
        if not c["check_evidence"]["requires_review"] and c["line_id"] not in consumed
    ]
    return True, eligible[0] if len(eligible) == 1 else None


def linked_photos(db, row):
    if not row.transaction_id or not row.transaction_line_id:
        return {"original_photos": [], "additional_check_photos": []}
    return {
        "original_photos": _photos(db, row.transaction_id),
        "additional_check_photos": _photos(db, row.transaction_id, cleared=True),
    }


def refuse_duplicate_post(db, row, account_id):
    """A photographed exact-reference check is for Match, never Add.

    A second statement occurrence of an already linked check is also not
    permission to post it again. This is deliberately conservative.
    """
    from fastapi import HTTPException
    from app.models.banking import BankTransaction, BankAccount
    from app.services.bank_matching import candidate_lines

    if row.amount >= 0 or not _number(row.check_number):
        return
    candidates = annotate(
        db, row, candidate_lines(db, account_id, row.amount, row.date, WINDOW)
    )
    if any(c.get("check_evidence", {}).get("reference_matches") for c in candidates):
        raise HTTPException(
            409,
            "A photographed check with this reference already exists. Review Match instead of Add.",
        )
    linked = (
        db.query(BankTransaction)
        .join(BankAccount, BankTransaction.bank_account_id == BankAccount.id)
        .filter(
            BankAccount.account_id == account_id,
            BankTransaction.id != row.id,
            BankTransaction.amount == row.amount,
            BankTransaction.date >= row.date - timedelta(days=WINDOW),
            BankTransaction.date <= row.date + timedelta(days=WINDOW),
            BankTransaction.transaction_line_id.is_not(None),
        )
        .all()
    )
    if any(
        _number(other.check_number) == _number(row.check_number)
        and _photos(db, other.transaction_id)
        for other in linked
    ):
        raise HTTPException(
            409,
            "A photographed check with this reference has already cleared. Review the duplicate statement line.",
        )
