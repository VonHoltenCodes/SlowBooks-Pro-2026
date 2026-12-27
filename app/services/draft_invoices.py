# ============================================================================
# Draft invoices: saved with "Save As Draft", and not in the books until they
# are posted. A draft posts nothing, moves no stock and is no part of what is
# owed, so it is settled by no means either: not paid, not credited, not
# emailed. The screens never offer one; a request that names one anyway is
# refused in one sentence, as a draft bill is (services/bill_holds.py).
# ============================================================================

from __future__ import annotations

from fastapi import HTTPException

from app.models.invoices import InvoiceStatus

PAID_OR_CREDITED = "be paid or credited"


def is_draft(invoice) -> bool:
    return invoice is not None and invoice.status == InvoiceStatus.DRAFT


def draft_message(db, invoice, what: str = PAID_OR_CREDITED, then: str = ""):
    """ "Invoice 1042 is a draft: it is not posted, so it cannot be paid or
    credited yet." The document by its own name, as data."""
    from app.services.donor_documents import invoice_name
    from app.services.terminology import said, terms_from_db

    return said(
        "{} {} is a draft: it is not posted, so it cannot " + what + " yet." + then,
        invoice_name(invoice, terms_from_db(db)),
        invoice.invoice_number,
    )


def refuse_if_draft(db, invoice, what: str = PAID_OR_CREDITED, then: str = "") -> None:
    """409 Conflict for a draft invoice, in the same words wherever something
    only a posted invoice can do is asked of it."""
    if is_draft(invoice):
        raise HTTPException(
            status_code=409, detail=draft_message(db, invoice, what, then)
        )


def refuse_status_change(db, invoice, wanted) -> None:
    """An edit's status cannot take an invoice into the books or out of
    them: a draft is posted by its own action, with everything an ordinary
    save checks, and a posted invoice is voided, never made a draft."""
    from app.services.donor_documents import invoice_name
    from app.services.terminology import said, terms_from_db

    if is_draft(invoice):
        if wanted != InvoiceStatus.DRAFT:
            raise HTTPException(
                status_code=409,
                detail=said(
                    "{} {} is a draft, and an edit does not post it: use POST {}",
                    invoice_name(invoice, terms_from_db(db)),
                    invoice.invoice_number,
                    f"/api/invoices/{invoice.id}/post",
                ),
            )
    elif wanted == InvoiceStatus.DRAFT:
        raise HTTPException(
            status_code=409,
            detail=said(
                "{} {} is posted, so it cannot be made a draft again. "
                'Not marked sent is "open".',
                invoice_name(invoice, terms_from_db(db)),
                invoice.invoice_number,
            ),
        )
