"""What was open on a past date: the invoices, bills, credits and payments an
aging report ages as of that date.

What a document has open today is its definition's (app/db_definitions.py,
#1843), not the figure stored on it. To read it as of an earlier date, start
from that and put back what came off it afterwards: the payments dated after
the date, the credit memos (write-offs and early-payment
discounts too) and vendor credits dated after it. A document that is void
today was net zero all along, because a void reverses on the document's own
date; one whose void entry is dated after the date was still open then.

Payments, credits and the documents they settle are never counted before the
later of the two dates, so the total equals account 1100 / 2000 on the
Balance Sheet for the same date. Amounts are in each document's own currency,
and in home currency as the ledger carries them: each payment at the rate of
the document it was applied to, rounded on its own. For a date after every
document they add up to sbp_customer_balance and sbp_vendor_balance.

An invoice or bill paid for more than it came to (an import, or a program
writing to the database) is open for less than nothing: a credit.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.bills import (
    Bill,
    BillPayment,
    BillPaymentAllocation,
    BillStatus,
)
from app.models.credit_memos import CreditApplication, CreditMemo, CreditMemoStatus
from app.models.invoices import INVOICE_NOT_POSTED, Invoice, InvoiceStatus
from app.models.payments import Payment, PaymentAllocation
from app.models.transactions import Transaction, TransactionLine
from app.models.vendor_credits import (
    VendorCredit,
    VendorCreditApplication,
    VendorCreditStatus,
)
from app.services.accounting import _q

ZERO = Decimal("0")


def _dec(value) -> Decimal:
    return Decimal(str(value or 0))


def _not_void(column):
    return or_(column.is_(False), column.is_(None))


_VOID = {Invoice: InvoiceStatus.VOID, Bill: BillStatus.VOID}


def _void_after(db: Session, source_type: str, model, as_of: date) -> set[int]:
    """Ids of voided `model` rows whose void entry is dated after `as_of`
    (the entry sits on the document's date, so this is empty unless an
    import or a repair dated it later)."""
    rows = (
        db.query(Transaction.source_id)
        .filter(Transaction.source_type == source_type, Transaction.date > as_of)
        .all()
    )
    ids = {r[0] for r in rows}
    if not ids:
        return set()
    return {
        r[0]
        for r in db.query(model.id)
        .filter(model.id.in_(ids), model.status == _VOID[model])
        .all()
    }


def late_fees(db: Session, invoice_ids=None) -> dict[int, list[tuple[date, Decimal]]]:
    """Invoice id -> [(date, amount)] of the late fees standing on it. A fee
    posts its own A/R debit (source_type "late_fee") and is also added to the
    invoice's total and balance; a fee voided in the journal is not standing."""
    from app.services.qbo_documents import REVERSALS

    q = db.query(Transaction).filter(Transaction.source_type == "late_fee")
    if invoice_ids is not None:
        q = q.filter(Transaction.source_id.in_(invoice_ids))
    out: dict[int, list[tuple[date, Decimal]]] = {}
    for txn in q.order_by(Transaction.date, Transaction.id):
        reversed_ = (
            db.query(Transaction.id)
            .filter(
                Transaction.source_type.in_(REVERSALS),
                Transaction.source_id == txn.id,
            )
            .first()
        )
        if reversed_ is not None:
            continue
        amount = _dec(
            db.query(func.sum(TransactionLine.debit))
            .filter(TransactionLine.transaction_id == txn.id)
            .scalar()
        )
        if amount > 0:
            out.setdefault(txn.source_id, []).append((txn.date, amount))
    return out


def standing_late_fee(db: Session, invoice_id: int) -> Decimal:
    """The late fees standing on one invoice, whatever their date."""
    return sum((a for _, a in late_fees(db, [invoice_id]).get(invoice_id, [])), ZERO)


def _home(amount, rate) -> Decimal:
    from app.services.contact_balances import home_amount

    return home_amount(amount, rate)


def _put_back(rows) -> dict[int, tuple[Decimal, Decimal]]:
    """{document id: (amount, home amount)} of (id, amount, document's rate)
    rows, each converted on its own as its posting was."""
    out: dict[int, tuple[Decimal, Decimal]] = {}
    for doc_id, amount, rate in rows:
        had, had_home = out.get(doc_id, (ZERO, ZERO))
        out[doc_id] = (had + _dec(amount), had_home + _home(amount, rate))
    return out


_NONE = (ZERO, ZERO)


def open_invoices_home_as_of(
    db: Session, as_of: date, customer_ids=None
) -> list[tuple[Invoice, Decimal, Decimal]]:
    """Every invoice dated on or before `as_of` with what was still owed on
    it then, in its own currency and in home currency; those with neither
    are left out. `customer_ids` limits the answer to those customers'."""
    from app.services.returned_checks import return_dates, returned_ids

    applied = (
        db.query(
            PaymentAllocation.invoice_id,
            PaymentAllocation.amount,
            Invoice.exchange_rate,
        )
        .join(Payment, PaymentAllocation.payment_id == Payment.id)
        .join(Invoice, PaymentAllocation.invoice_id == Invoice.id)
    )
    credited = (
        db.query(CreditApplication.invoice_id, CreditApplication.amount)
        .join(CreditMemo, CreditApplication.credit_memo_id == CreditMemo.id)
        .filter(CreditMemo.status != CreditMemoStatus.VOID, CreditMemo.date > as_of)
    )
    q = db.query(
        Invoice,
        defs.invoice_settlement.c.balance_due,
        defs.invoice_settlement.c.home_balance_due,
    ).join(defs.invoice_settlement, defs.invoice_settlement.c.invoice_id == Invoice.id)
    if customer_ids is not None:
        customer_ids = list(customer_ids)
        q = q.filter(Invoice.customer_id.in_(customer_ids))
        applied = applied.filter(Invoice.customer_id.in_(customer_ids))
        credited = credited.join(
            Invoice, CreditApplication.invoice_id == Invoice.id
        ).filter(Invoice.customer_id.in_(customer_ids))
    later_paid = _put_back(
        applied.filter(
            _not_void(Payment.is_voided),
            Payment.date > as_of,
            # one the bank returned (#1841) is off the balance already
            Payment.id.notin_(returned_ids()),
        )
    )
    # a credit memo is in home currency, and so is the invoice it pays
    later_credited: dict[int, Decimal] = {}
    for iid, amt in credited:
        later_credited[iid] = later_credited.get(iid, ZERO) + _dec(amt)
    # a payment received by `as_of` and returned after it still paid then
    not_back_yet = [pid for pid, day in return_dates(db).items() if day > as_of]
    still_paid = (
        _put_back(applied.filter(Payment.id.in_(not_back_yet), Payment.date <= as_of))
        if not_back_yet
        else {}
    )
    later = set(later_paid) | set(later_credited)
    voided_later = _void_after(db, "invoice_void", Invoice, as_of)

    live = and_(
        Invoice.status.notin_(INVOICE_NOT_POSTED),
        or_(
            defs.invoice_settlement.c.balance_due != 0,
            defs.invoice_settlement.c.home_balance_due != 0,
            Invoice.id.in_(later),
        ),
    )
    defs.before_reading(db)
    rows = (
        q.filter(Invoice.date <= as_of, or_(live, Invoice.id.in_(voided_later)))
        .order_by(Invoice.date, Invoice.id)
        .all()
    )
    # A fee is in the invoice's total from the day it posts: before that day
    # the invoice owed without it, as 1100 did.
    fees = late_fees(db, [inv.id for inv, _, _ in rows])
    out = []
    for inv, due, home in rows:
        rate = inv.exchange_rate
        if inv.status == InvoiceStatus.VOID:
            # open until its void entry, as booked: net of retainage held
            bal, home = _as_billed(inv)
        else:
            paid, paid_home = later_paid.get(inv.id, _NONE)
            then, then_home = still_paid.get(inv.id, _NONE)
            credit = later_credited.get(inv.id, ZERO)
            bal = _dec(due) + paid + credit - then
            home = _dec(home) + paid_home + credit - then_home
        fee = sum((a for d, a in fees.get(inv.id, []) if d > as_of), ZERO)
        if fee:
            bal -= fee
            home -= _home(inv.total, rate) - _home(_dec(inv.total) - fee, rate)
        if bal != 0 or home != 0:
            out.append((inv, bal, home))
    return out


def _as_billed(doc) -> tuple[Decimal, Decimal]:
    """What a document's own posting put on its control account, in its own
    currency and in home currency."""
    parts = [_dec(doc.total), -_dec(doc.retainage_held)]
    if isinstance(doc, Invoice):
        # billed on top of the total; a release bill's total is the release
        parts.append(_dec(doc.retainage_released))
    return (
        sum(parts, ZERO),
        sum((_home(part, doc.exchange_rate) for part in parts), ZERO),
    )


def open_invoices_as_of(db: Session, as_of: date) -> list[tuple[Invoice, Decimal]]:
    """`open_invoices_home_as_of`, in each invoice's own currency."""
    return [
        (inv, bal) for inv, bal, _ in open_invoices_home_as_of(db, as_of) if bal != 0
    ]


def open_bills_home_as_of(
    db: Session,
    as_of: date,
    bill_ids: Optional[set[int]] = None,
    vendor_ids=None,
) -> list[tuple[Bill, Decimal, Decimal]]:
    """Every bill dated on or before `as_of` with what was still owed on it
    then, in its own currency and in home currency. Drafts are not payables.
    `bill_ids` limits the answer to those bills, `vendor_ids` to those
    vendors'."""
    applied = (
        db.query(
            BillPaymentAllocation.bill_id,
            BillPaymentAllocation.amount,
            Bill.exchange_rate,
        )
        .join(BillPayment, BillPaymentAllocation.bill_payment_id == BillPayment.id)
        .join(Bill, BillPaymentAllocation.bill_id == Bill.id)
        .filter(_not_void(BillPayment.is_voided), BillPayment.date > as_of)
    )
    credited = (
        db.query(VendorCreditApplication.bill_id, VendorCreditApplication.amount)
        .join(
            VendorCredit,
            VendorCreditApplication.vendor_credit_id == VendorCredit.id,
        )
        .join(Bill, VendorCreditApplication.bill_id == Bill.id)
        .filter(
            VendorCredit.status != VendorCreditStatus.VOID, VendorCredit.date > as_of
        )
    )
    q = db.query(
        Bill,
        defs.bill_settlement.c.balance_due,
        defs.bill_settlement.c.home_balance_due,
    ).join(defs.bill_settlement, defs.bill_settlement.c.bill_id == Bill.id)
    if vendor_ids is not None:
        vendor_ids = list(vendor_ids)
        q = q.filter(Bill.vendor_id.in_(vendor_ids))
        applied = applied.filter(Bill.vendor_id.in_(vendor_ids))
        credited = credited.filter(Bill.vendor_id.in_(vendor_ids))
    if bill_ids is not None:
        q = q.filter(Bill.id.in_(bill_ids))
    later_paid = _put_back(applied)
    later_credited: dict[int, Decimal] = {}
    for bid, amt in credited:
        later_credited[bid] = later_credited.get(bid, ZERO) + _dec(amt)
    later = set(later_paid) | set(later_credited)
    voided_later = _void_after(db, "bill_void", Bill, as_of)
    live = and_(
        Bill.status.notin_([BillStatus.VOID, BillStatus.DRAFT]),
        or_(
            defs.bill_settlement.c.balance_due != 0,
            defs.bill_settlement.c.home_balance_due != 0,
            Bill.id.in_(later),
        ),
    )
    defs.before_reading(db)
    out = []
    for bill, due, home in q.filter(
        Bill.date <= as_of, or_(live, Bill.id.in_(voided_later))
    ).order_by(Bill.date, Bill.id):
        if bill.status == BillStatus.VOID:
            bal, home = _as_billed(bill)
        else:
            paid, paid_home = later_paid.get(bill.id, _NONE)
            credit = later_credited.get(bill.id, ZERO)
            bal = _dec(due) + paid + credit
            home = _dec(home) + paid_home + credit
        if bal != 0 or home != 0:
            out.append((bill, bal, home))
    return out


def open_bills_as_of(
    db: Session, as_of: date, bill_ids: Optional[set[int]] = None
) -> list[tuple[Bill, Decimal]]:
    """`open_bills_home_as_of`, in each bill's own currency."""
    return [
        (bill, bal)
        for bill, bal, _ in open_bills_home_as_of(db, as_of, bill_ids)
        if bal != 0
    ]


def unapplied_credit_memos_as_of(
    db: Session, as_of: date, customer_ids=None
) -> list[tuple[CreditMemo, Decimal]]:
    """Credit memos dated on or before `as_of` with the part not yet applied
    to an invoice then (an application to an invoice dated after `as_of` was
    not made yet), nor refunded by then (#1840)."""
    from app.services.customer_refunds import CREDIT_MEMO_REFUND, refunded

    later = {
        cid: _dec(amt)
        for cid, amt in db.query(
            CreditApplication.credit_memo_id, func.sum(CreditApplication.amount)
        )
        .join(Invoice, CreditApplication.invoice_id == Invoice.id)
        .filter(Invoice.date > as_of, Invoice.status.notin_(INVOICE_NOT_POSTED))
        .group_by(CreditApplication.credit_memo_id)
        .all()
    }
    refunded_later = refunded(db, CREDIT_MEMO_REFUND, after=as_of)
    out = []
    remaining = defs.credit_memo_remaining
    q = (
        db.query(CreditMemo, remaining.c.balance_remaining)
        .join(remaining, remaining.c.credit_memo_id == CreditMemo.id)
        .filter(CreditMemo.status != CreditMemoStatus.VOID, CreditMemo.date <= as_of)
    )
    if customer_ids is not None:
        q = q.filter(CreditMemo.customer_id.in_(list(customer_ids)))
    defs.before_reading(db)
    for cm, now in q.order_by(CreditMemo.id):
        left = _dec(now) + later.get(cm.id, ZERO) + refunded_later.get(cm.id, ZERO)
        if left != 0:
            out.append((cm, left))
    return out


def unapplied_payments_as_of(
    db: Session, as_of: date, customer_ids=None
) -> list[tuple[Payment, Decimal]]:
    """Payments dated on or before `as_of` with the part not applied to an
    invoice or a journal line (#1288) then, nor refunded by then (#1840), in
    the payment's currency. One the bank returned by then (#1841) is no
    credit."""
    from app.services import ledger_applications as la
    from app.services.customer_refunds import PAYMENT_REFUND, refunded
    from app.services.returned_checks import return_dates, returned_ids

    applied = {
        pid: _dec(amt)
        for pid, amt in db.query(
            PaymentAllocation.payment_id, func.sum(PaymentAllocation.amount)
        ).join(Invoice, PaymentAllocation.invoice_id == Invoice.id)
        # an invoice is only void under a payment the bank returned, which
        # was a credit until it did
        .filter(
            Invoice.date <= as_of,
            or_(
                Invoice.status.notin_(INVOICE_NOT_POSTED),
                PaymentAllocation.payment_id.notin_(returned_ids()),
            ),
        )
        .group_by(PaymentAllocation.payment_id)
        .all()
    }
    on_ledger = la.paid_by_payment(db, la.RECEIVABLE, as_of)
    returned = return_dates(db)
    given_back = refunded(db, PAYMENT_REFUND, until=as_of)
    out = []
    q = db.query(Payment).filter(_not_void(Payment.is_voided), Payment.date <= as_of)
    if customer_ids is not None:
        q = q.filter(Payment.customer_id.in_(list(customer_ids)))
    for p in q:
        if p.id in returned and returned[p.id] <= as_of:
            continue
        # one applied for more than it came to has nothing left, as
        # sbp_payment_remaining reads it
        spent = applied.get(p.id, ZERO) + on_ledger.get(p.id, ZERO)
        left = max(_dec(p.amount) - spent, ZERO)
        left = _q(left - given_back.get(p.id, ZERO))
        if left != 0:
            out.append((p, left))
    return out


def unapplied_vendor_credits_as_of(
    db: Session, as_of: date, vendor_ids=None
) -> list[tuple[VendorCredit, Decimal]]:
    """Vendor credits dated on or before `as_of` with the part not applied to
    a bill then."""
    later = {
        vid: _dec(amt)
        for vid, amt in db.query(
            VendorCreditApplication.vendor_credit_id,
            func.sum(VendorCreditApplication.amount),
        )
        .join(Bill, VendorCreditApplication.bill_id == Bill.id)
        .filter(Bill.date > as_of, Bill.status != BillStatus.VOID)
        .group_by(VendorCreditApplication.vendor_credit_id)
        .all()
    }
    out = []
    remaining = defs.vendor_credit_remaining
    q = (
        db.query(VendorCredit, remaining.c.balance_remaining)
        .join(remaining, remaining.c.vendor_credit_id == VendorCredit.id)
        .filter(
            VendorCredit.status != VendorCreditStatus.VOID, VendorCredit.date <= as_of
        )
    )
    if vendor_ids is not None:
        q = q.filter(VendorCredit.vendor_id.in_(list(vendor_ids)))
    defs.before_reading(db)
    for vc, now in q.order_by(VendorCredit.id):
        left = _dec(now) + later.get(vc.id, ZERO)
        if left != 0:
            out.append((vc, left))
    return out


def unapplied_bill_payments_as_of(
    db: Session, as_of: date, vendor_ids=None
) -> list[tuple[BillPayment, Decimal]]:
    """Bill payments dated on or before `as_of` with the part not applied to
    a bill or a journal line (#1288) then."""
    from app.services import ledger_applications as la

    on_ledger = la.paid_by_payment(db, la.PAYABLE, as_of)
    applied = {
        pid: _dec(amt)
        for pid, amt in db.query(
            BillPaymentAllocation.bill_payment_id,
            func.sum(BillPaymentAllocation.amount),
        )
        .join(Bill, BillPaymentAllocation.bill_id == Bill.id)
        .filter(Bill.date <= as_of, Bill.status != BillStatus.VOID)
        .group_by(BillPaymentAllocation.bill_payment_id)
        .all()
    }
    out = []
    q = db.query(BillPayment).filter(
        _not_void(BillPayment.is_voided), BillPayment.date <= as_of
    )
    if vendor_ids is not None:
        q = q.filter(BillPayment.vendor_id.in_(list(vendor_ids)))
    for p in q:
        left = _q(_dec(p.amount) - applied.get(p.id, ZERO) - on_ledger.get(p.id, ZERO))
        if left > 0:
            out.append((p, left))
    return out
