"""What a customer owes, and what is owed to a vendor: the readers of
sbp_customer_balance and sbp_vendor_balance (app/db_definitions.py), where
each is defined once, in the database (#1843).

``Customer.balance`` and ``Vendor.balance`` are stored columns that no
posting path writes, and nothing reads them. The open documents are the
sub-ledger, so the balance is summed from them, in home currency, the way
account 1100 / 2000 carries it:

    customer = open invoices' balance due
               − credit memos not yet applied
               − payments (or parts of payments) not yet applied or refunded
               + journal lines on A/R naming the customer (#897)
    vendor   = open bills' balance due
               − vendor credits not yet applied
               − bill payments (or parts) not yet applied
               + journal entries on A/P naming the vendor (#897)

A foreign-currency document counts at the rate it was booked at (amount ×
exchange_rate), as its journal entry did, and so does each payment applied to
it; an unapplied payment at the rate it was received at, which is what its
unallocated remainder relieved.

The balance on a date is read by the A/R and A/P Aging's own functions
(open_balances), which start from the same views and put back what came
after the date; for a date after every document the two are one figure.

Every function answers for many contacts in a constant number of grouped
queries, so a list page never runs one query per row.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.payments import Payment
from app.services.accounting import _q

ZERO = Decimal("0")

# Beyond this many ids an IN list is no cheaper than reading every row, and
# a very long one can exceed a backend's bound-parameter limit.
_MAX_IN = 500


def home_amount(amount, rate) -> Decimal:
    """``amount`` in home currency at a document's booked rate (NULL = 1)."""
    return _q(Decimal(str(amount or 0)) * Decimal(str(rate or 1)))


def _ids(ids: Optional[Iterable[int]]) -> Optional[list[int]]:
    if ids is None:
        return None
    ids = sorted({int(i) for i in ids})
    return ids if len(ids) <= _MAX_IN else None


@dataclass(frozen=True)
class UnappliedPayment:
    """A live payment with money not yet applied to any invoice."""

    payment_id: int
    customer_id: int
    date: date
    currency: Optional[str]
    exchange_rate: Decimal
    amount: Decimal  # the whole payment, document currency
    # the part not on any invoice and not refunded, document currency
    unapplied: Decimal

    @property
    def unapplied_home(self) -> Decimal:
        return home_amount(self.unapplied, self.exchange_rate)


def _not_voided(column):
    return or_(column.is_(False), column.is_(None))


def unapplied_payments(
    db: Session,
    customer_ids: Optional[Iterable[int]] = None,
    start: Optional[date] = None,
    end: Optional[date] = None,
) -> list[UnappliedPayment]:
    """Every non-void customer payment dated in [start, end] whose amount is
    more than what is allocated to invoices — a prepayment, an overpayment,
    or a payment recorded without applying it — less what of it was refunded
    (#1840). One the bank returned (#1841) is no credit."""
    left = defs.payment_remaining
    q = (
        db.query(Payment, left.c.unapplied)
        .join(left, left.c.payment_id == Payment.id)
        .filter(left.c.unapplied > 0)
    )
    ids = _ids(customer_ids)
    if ids is not None:
        q = q.filter(Payment.customer_id.in_(ids))
    if start is not None:
        q = q.filter(Payment.date >= start)
    if end is not None:
        q = q.filter(Payment.date <= end)
    wanted = None if customer_ids is None else {int(i) for i in customer_ids}
    defs.before_reading(db)
    return [
        UnappliedPayment(
            payment_id=p.id,
            customer_id=p.customer_id,
            date=p.date,
            currency=p.currency,
            exchange_rate=Decimal(str(p.exchange_rate or 1)),
            amount=_q(p.amount),
            unapplied=_q(unapplied),
        )
        for p, unapplied in q.order_by(Payment.date, Payment.id)
        if wanted is None or p.customer_id in wanted
    ]


def _balances(db: Session, view, key: str, wanted_ids) -> dict[int, Decimal]:
    """{contact id: balance} from a balance view, those that owe or hold
    something; one read however many are asked for."""
    q = db.query(view.c[key], view.c.balance)
    ids = _ids(wanted_ids)
    if ids is not None:
        if not ids:
            return {}
        q = q.filter(view.c[key].in_(ids))
    wanted = None if wanted_ids is None else {int(i) for i in wanted_ids}
    defs.before_reading(db)
    return {
        cid: _q(balance)
        for cid, balance in q
        if balance and (wanted is None or cid in wanted)
    }


def customer_balances(
    db: Session,
    customer_ids: Optional[Iterable[int]] = None,
    as_of: Optional[date] = None,
) -> dict[int, Decimal]:
    """Home-currency balance per customer id; ids with no open documents
    are absent (read them as zero). With `as_of`, the balance as it stood on
    that date, read the way the A/R Aging reads it (#930, #939): each
    invoice dated on or before it at what was still owed then (the payments
    and credits applied to it by that date), each payment and credit memo
    dated on or before it at the part not yet applied then, and the named
    journal lines to that date. Books Check sets these beside a ledger and
    an aging as of today, so a document, a payment or an application on the
    far side of the date is neither side's yet."""
    if customer_ids is not None:
        customer_ids = list(customer_ids)  # read more than once below
    if as_of is None:
        return _balances(db, defs.customer_balance, "customer_id", customer_ids)

    from app.services.control_journal_lines import by_party, receivable_lines
    from app.services.open_balances import (
        open_invoices_home_as_of,
        unapplied_credit_memos_as_of,
        unapplied_payments_as_of,
    )

    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    ids = _ids(customer_ids)
    for inv, _open_amount, home in open_invoices_home_as_of(db, as_of, ids):
        out[inv.customer_id] += home
    for cm, left in unapplied_credit_memos_as_of(db, as_of, ids):
        out[cm.customer_id] -= _q(left)
    for p, left in unapplied_payments_as_of(db, as_of, ids):
        out[p.customer_id] -= home_amount(left, p.exchange_rate)
    # a journal line on A/R that names the customer, as QuickBooks keeps one
    # and an import carries it (#897)
    for cid, amount in by_party(receivable_lines(db, as_of, named_only=True)).items():
        out[cid] += amount
    return _asked_for(out, customer_ids)


def _asked_for(balances: dict, ids) -> dict[int, Decimal]:
    if ids is None:
        return dict(balances)
    wanted = {int(i) for i in ids}
    return {cid: amount for cid, amount in balances.items() if cid in wanted}


def customer_balance(db: Session, customer_id: int) -> Decimal:
    return customer_balances(db, [customer_id]).get(customer_id, ZERO)


def vendor_balances(
    db: Session,
    vendor_ids: Optional[Iterable[int]] = None,
    as_of: Optional[date] = None,
) -> dict[int, Decimal]:
    """Home-currency amount owed per vendor id (absent = zero). With
    `as_of`, the amount as it stood on that date, read the way the A/P Aging
    reads it (#930, #939): bills dated on or before it at what was still
    owed then, bill payments and vendor credits dated on or before it at the
    part not yet applied then, and the named entries to that date."""
    if vendor_ids is not None:
        vendor_ids = list(vendor_ids)  # read more than once below
    if as_of is None:
        return _balances(db, defs.vendor_balance, "vendor_id", vendor_ids)

    from app.services.control_journal_lines import by_party, payable_lines
    from app.services.open_balances import (
        open_bills_home_as_of,
        unapplied_bill_payments_as_of,
        unapplied_vendor_credits_as_of,
    )

    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    ids = _ids(vendor_ids)
    for bill, _open_amount, home in open_bills_home_as_of(db, as_of, vendor_ids=ids):
        out[bill.vendor_id] += home
    for vc, left in unapplied_vendor_credits_as_of(db, as_of, ids):
        out[vc.vendor_id] -= _q(left)
    for bp, left in unapplied_bill_payments_as_of(db, as_of, ids):
        out[bp.vendor_id] -= home_amount(left, bp.exchange_rate)
    # a journal entry on A/P that names the vendor (#897)
    for vid, amount in by_party(payable_lines(db, as_of, named_only=True)).items():
        out[vid] += amount
    return _asked_for(out, vendor_ids)


def vendor_balance(db: Session, vendor_id: int) -> Decimal:
    return vendor_balances(db, [vendor_id]).get(vendor_id, ZERO)
