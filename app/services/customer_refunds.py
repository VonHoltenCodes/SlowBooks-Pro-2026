"""A customer's credit paid back to them (#1840).

A credit is money the customer is owed: the part of a payment not applied to
an invoice, or what is left of a credit memo. Both already took it off
Accounts Receivable, so paying it back is one entry, dated the day the money
went out:

    DR  Accounts Receivable       the credit is used up
    CR  the bank or card account  the money that left

The cash basis reads the same entry with its own lines (#483). An unapplied
payment was counted there as Unapplied Cash Payment Income, so that income is
taken back. A credit memo counts for nothing on the cash basis until money
moves, so its refund is what takes back the sale: the memo's own income and
sales tax lines, in the proportion refunded.

The entry is the refund: `source_type` says which kind of credit it paid back
and `source_id` which one, and it stands until a void entry points at it.
There is no refund table to fall out of step with the ledger.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import exists
from sqlalchemy.orm import Session, aliased

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.payments import Payment
from app.models.transactions import (
    BASIS_BOTH,
    Transaction,
    TransactionLine,
)
from app.services.accounting import (
    _q,
    all_lines,
    create_journal_entry,
    get_ar_account_id,
    reversing_lines,
)
from app.services.closing_date import check_closing_date
from app.services.stored_figures import settled

ZERO = Decimal("0")

PAYMENT_REFUND = "payment_refund"
CREDIT_MEMO_REFUND = "credit_memo_refund"
REFUND_SOURCES = (PAYMENT_REFUND, CREDIT_MEMO_REFUND)

# the document each kind pays back
_MODELS = {PAYMENT_REFUND: Payment, CREDIT_MEMO_REFUND: CreditMemo}
_VOIDS = {
    PAYMENT_REFUND: "payment_refund_void",
    CREDIT_MEMO_REFUND: "credit_memo_refund_void",
}


@dataclass(frozen=True)
class Refund:
    """One standing refund."""

    id: int  # its entry
    document_id: int
    date: date
    amount: Decimal
    account_id: int
    account_name: str
    reference: str
    printable: bool  # paid from a bank account, so it can print as a check


def standing(source_type: str, void_type: str):
    """The filter for entries of `source_type` no `void_type` entry reversed."""
    reversal = aliased(Transaction)
    return (
        Transaction.source_type == source_type,
        ~exists().where(
            reversal.source_type == void_type, reversal.source_id == Transaction.id
        ),
    )


def live_refunds(
    db: Session, kind: str, document_ids: Optional[Iterable[int]] = None
) -> list[Refund]:
    """The standing refunds of `kind`, oldest first; `document_ids` limits
    them to those payments or credit memos."""
    q = (
        db.query(Transaction, TransactionLine, Account)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            *standing(kind, _VOIDS[kind]),
            # the money's own line; the cash-basis lines are not it
            TransactionLine.basis == BASIS_BOTH,
            TransactionLine.credit > 0,
        )
    )
    if document_ids is not None:
        ids = sorted({int(i) for i in document_ids})
        if not ids:
            return []
        q = q.filter(Transaction.source_id.in_(ids))
    return [
        Refund(
            id=txn.id,
            document_id=txn.source_id,
            date=txn.date,
            amount=_q(line.credit),
            account_id=account.id,
            account_name=account.name,
            reference=txn.reference or "",
            printable=account.bank_kind == "bank",
        )
        for txn, line, account in q.order_by(Transaction.date, Transaction.id)
    ]


def refunded(
    db: Session,
    kind: str,
    document_ids: Optional[Iterable[int]] = None,
    *,
    until: Optional[date] = None,
    after: Optional[date] = None,
) -> dict[int, Decimal]:
    """{payment or credit memo id: how much of it was paid back}, counting
    the refunds dated on or before `until`, or after `after`, when given."""
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for r in live_refunds(db, kind, document_ids):
        if until is not None and r.date > until:
            continue
        if after is not None and r.date <= after:
            continue
        out[r.document_id] += r.amount
    return dict(out)


def refunded_amount(db: Session, kind: str, document_id: int) -> Decimal:
    return refunded(db, kind, [document_id]).get(document_id, ZERO)


def customer_of(db: Session, txn: Transaction) -> Optional[Customer]:
    """The customer a refund's entry paid back; None for any other entry."""
    model = _MODELS.get(txn.source_type)
    doc = db.get(model, txn.source_id) if model and txn.source_id else None
    return db.get(Customer, doc.customer_id) if doc else None


def refuse_if_refunded(db: Session, kind: str, document_id: int, doing: str) -> None:
    """A credit paid back to the customer can't be voided from under its
    refund: the bank would still show the money leaving for nothing."""
    amount = refunded_amount(db, kind, document_id)
    if amount <= 0:
        return
    what = "payment" if kind == PAYMENT_REFUND else "credit memo"
    raise HTTPException(
        status_code=409,
        detail=(
            f"${amount:,.2f} of this {what} was refunded to the customer, so it "
            f"can't be {doing}. Void the refund first."
        ),
    )


def claim(
    db: Session, model, row_id: int, busy: str, column: str = "discount_override"
) -> None:
    """Write the row before anything is read (#665). On SQLite the write
    opens the transaction and takes the database's write lock, so a second
    request waits here for the first to commit and reads what it posted;
    on PostgreSQL it is the row's lock. The value is left as it was."""
    from sqlalchemy.exc import OperationalError

    same = getattr(model, column)
    try:
        db.query(model).filter(model.id == row_id).update(
            {same: same},
            synchronize_session=False,
        )
    except OperationalError as e:
        if "locked" in str(e.orig).lower():
            raise HTTPException(status_code=409, detail=busy) from e
        raise


_BUSY = "Another change to this credit is being saved; try again in a moment."
_NOT_FOUND = {
    PAYMENT_REFUND: "Payment not found",
    CREDIT_MEMO_REFUND: "Credit memo not found",
}


def _locked(db: Session, kind: str, document_id: int):
    """The payment or credit memo, held for this request: two refunds at
    once, or a refund and an apply, must not both spend the same credit."""
    model = _MODELS[kind]
    claim(db, model, document_id, _BUSY)
    doc = db.query(model).filter(model.id == document_id).with_for_update().first()
    if doc is None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND[kind])
    return doc


def payment_credit(db: Session, payment: Payment) -> Decimal:
    """What is left of a payment as a credit, by its definition
    (sbp_payment_remaining): its amount less what it paid on invoices and
    journal lines and what was refunded."""
    from app.services.ledger_applications import unapplied

    db.flush()
    return max(unapplied(db, [payment.id]).get(payment.id, ZERO), ZERO)


def _available(db: Session, kind: str, doc) -> Decimal:
    if kind == PAYMENT_REFUND:
        if doc.is_voided:
            raise HTTPException(
                status_code=400,
                detail="This payment is void, so it has nothing to refund.",
            )
        from app.services.returned_checks import refuse_if_returned

        refuse_if_returned(db, doc.id, "refunded")
        return payment_credit(db, doc)
    if doc.status == CreditMemoStatus.VOID:
        raise HTTPException(
            status_code=400,
            detail="This credit memo is void, so it has nothing to refund.",
        )
    return max(_q(doc.balance_remaining or 0), ZERO)


def refuse_foreign(db: Session, doc, doing: str) -> None:
    from app.services.currency import document_currency, home_currency

    home = home_currency(db)
    currency = document_currency(doc, db)
    if currency != home:
        raise HTTPException(
            status_code=400,
            detail=(
                f"This payment is in {currency}. Only a payment in {home} can be "
                f"{doing} here."
            ),
        )


def post_refund(
    db: Session,
    kind: str,
    document_id: int,
    data,
    allow_duplicate: bool = False,
    from_clearing: bool = False,
) -> Transaction:
    """Pay a credit back to its customer: `data` is a CreditRefundCreate.
    Flushed, not committed. `from_clearing` is for a refund a payment
    provider made (#1692): the money left its clearing account, which is not
    a bank account a person may pick."""
    from app.services.bank_posting import require_bank_account
    from app.services.check_numbers import check_written, refuse_duplicate

    doc = _locked(db, kind, document_id)
    what = "payment" if kind == PAYMENT_REFUND else "credit memo"
    available = _available(db, kind, doc)
    if kind == PAYMENT_REFUND:
        refuse_foreign(db, doc, "refunded")
    if available <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"Nothing is left of this {what} to refund.",
        )
    amount = available if data.amount is None else _q(data.amount)
    if amount <= 0:
        raise HTTPException(
            status_code=400, detail="Enter an amount more than zero to refund."
        )
    if amount > available:
        raise HTTPException(
            status_code=400,
            detail=(
                f"${amount:,.2f} is more than the ${available:,.2f} left of this "
                f"{what} to refund."
            ),
        )
    if data.date < doc.date:
        raise HTTPException(
            status_code=400,
            detail=(
                f"The {what} is dated {doc.date.isoformat()}; a refund of it "
                "can't be dated before that."
            ),
        )
    check_closing_date(db, data.date)
    if from_clearing:
        account = db.get(Account, data.account_id)
    else:
        account = require_bank_account(db, data.account_id)
    if not account.is_active:
        raise HTTPException(
            status_code=400,
            detail=f"{account.name} is inactive. Make it active in the chart first.",
        )
    reference = (data.reference or "").strip()
    refuse_duplicate(db, account.id, reference, allow=allow_duplicate)
    # a refund paid out of a bank account under a number is a check (#1911);
    # one a payment provider made is not
    if not from_clearing:
        check_written(db, account.id, reference)

    customer = db.get(Customer, doc.customer_id)
    memo = f"Refund to {customer.name if customer else 'customer'}"
    if kind == CREDIT_MEMO_REFUND:
        memo += f" (credit memo {doc.memo_number})"
    ar_id = get_ar_account_id(db)
    # a credit memo's class and job were its header's; a payment's class is on
    # its own lines, as its entry has it (#686)
    line_class = doc.class_id if kind == PAYMENT_REFUND else None
    header = (
        {}
        if kind == PAYMENT_REFUND
        else {"class_id": doc.class_id, "job_id": doc.job_id}
    )
    lines = [
        {
            "account_id": ar_id,
            "debit": amount,
            "credit": ZERO,
            "description": memo,
            "class_id": line_class,
        },
        {
            "account_id": account.id,
            "debit": ZERO,
            "credit": amount,
            "description": memo,
            "class_id": line_class,
        },
    ]
    txn = create_journal_entry(
        db,
        data.date,
        memo,
        lines,
        source_type=kind,
        source_id=doc.id,
        reference=reference,
        **header,
    )
    if kind == CREDIT_MEMO_REFUND:
        settled(db, doc)
    db.flush()
    return txn


def void_refund(db: Session, kind: str, document_id: int, refund_id: int) -> None:
    """Take a refund back: its entry is reversed on its own date and the
    credit is the customer's again. Flushed, not committed."""
    from app.services.bank_posting import assert_not_reconciled, release_statement_links

    doc = _locked(db, kind, document_id)
    txn = db.get(Transaction, refund_id)
    if txn is None or txn.source_type != kind or txn.source_id != doc.id:
        raise HTTPException(status_code=404, detail="Refund not found")
    found = next(
        (r for r in live_refunds(db, kind, [doc.id]) if r.id == refund_id), None
    )
    if found is None:
        raise HTTPException(status_code=400, detail="This refund is already void")
    assert_not_reconciled(txn)
    check_closing_date(db, txn.date)
    create_journal_entry(
        db,
        txn.date,
        f"VOID {txn.description or ''}".strip(),
        # every line, the cash-basis ones too
        reversing_lines(all_lines(db, txn.id)),
        source_type=_VOIDS[kind],
        source_id=txn.id,
        reference=txn.reference or "",
        class_id=txn.class_id,
        job_id=txn.job_id,
    )
    release_statement_links(db, txn)
    if kind == CREDIT_MEMO_REFUND:
        settled(db, doc)
    db.flush()
