"""Each stored figure beside its definition (#1843).

An invoice's amount paid and balance due, a bill's, what is left of a credit,
an account's balance and an item's count are stored on their rows and kept
there by the code that posts. The definition of each is a view
(app/db_definitions.py). These read the two side by side and return the rows
where they differ, which Books Check lists; on books only the app has written
to there are none."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.accounts import Account
from app.models.bills import Bill, BillStatus
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.invoices import Invoice, InvoiceStatus
from app.models.items import Item
from app.models.vendor_credits import VendorCredit, VendorCreditStatus


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


@dataclass(frozen=True)
class Difference:
    """A stored figure that is not what its definition says."""

    row: object  # the invoice, bill, credit, account or item
    column: str
    stored: Decimal
    defined: Decimal

    @property
    def amount(self) -> Decimal:
        return self.stored - self.defined


def _differences(
    db: Session, model, view, key, pairs, where=(), order=(), as_of=None
) -> list[Difference]:
    """The rows of `model` where a stored column is not the view's, decided
    by the database so only those are read."""
    defs.before_reading(db)
    q = db.query(model, *(view.c[defined] for _, defined in pairs)).join(
        view, view.c[key] == model.id
    )
    q = q.filter(
        *where,
        or_(
            *(
                func.round(func.coalesce(getattr(model, stored), 0), 4)
                != func.round(view.c[defined], 4)
                for stored, defined in pairs
            )
        ),
    )
    if as_of is not None:
        q = q.filter(model.date <= as_of)
    out = []
    for row, *defined in q.order_by(*(order or (model.id,))):
        for (column, _), value in zip(pairs, defined):
            stored, value = _d(getattr(row, column)), _d(value)
            if stored != value:
                out.append(Difference(row, column, stored, value))
    return out


def invoices(db: Session, as_of: Optional[date] = None) -> list[Difference]:
    return _differences(
        db,
        Invoice,
        defs.invoice_settlement,
        "invoice_id",
        (("amount_paid", "amount_paid"), ("balance_due", "balance_due")),
        where=(Invoice.status != InvoiceStatus.VOID,),
        order=(Invoice.date, Invoice.id),
        as_of=as_of,
    )


def bills(db: Session, as_of: Optional[date] = None) -> list[Difference]:
    return _differences(
        db,
        Bill,
        defs.bill_settlement,
        "bill_id",
        (("amount_paid", "amount_paid"), ("balance_due", "balance_due")),
        where=(Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),),
        order=(Bill.date, Bill.id),
        as_of=as_of,
    )


def credit_memos(db: Session, as_of: Optional[date] = None) -> list[Difference]:
    return _differences(
        db,
        CreditMemo,
        defs.credit_memo_remaining,
        "credit_memo_id",
        (("balance_remaining", "balance_remaining"),),
        where=(CreditMemo.status != CreditMemoStatus.VOID,),
        order=(CreditMemo.date, CreditMemo.id),
        as_of=as_of,
    )


def vendor_credits(db: Session, as_of: Optional[date] = None) -> list[Difference]:
    return _differences(
        db,
        VendorCredit,
        defs.vendor_credit_remaining,
        "vendor_credit_id",
        (("balance_remaining", "balance_remaining"),),
        where=(VendorCredit.status != VendorCreditStatus.VOID,),
        order=(VendorCredit.date, VendorCredit.id),
        as_of=as_of,
    )


def accounts(db: Session) -> list[Difference]:
    return _differences(
        db,
        Account,
        defs.account_balance,
        "account_id",
        (("balance", "balance"),),
        order=(Account.account_number, Account.id),
    )


def items(db: Session) -> list[Difference]:
    """Items whose stock is tracked: on another the quantity is only a note a
    person typed, and nothing moves it."""
    return _differences(
        db,
        Item,
        defs.item_on_hand,
        "item_id",
        (("quantity_on_hand", "quantity"),),
        where=(Item.track_inventory.is_(True),),
        order=(Item.name, Item.id),
    )


def every(db: Session) -> dict[str, list[Difference]]:
    """Every stored figure that is off, by what it is on; {} when none is."""
    found = {
        "invoices": invoices(db),
        "bills": bills(db),
        "credit_memos": credit_memos(db),
        "vendor_credits": vendor_credits(db),
        "accounts": accounts(db),
        "items": items(db),
    }
    return {what: rows for what, rows in found.items() if rows}
