"""Each stored figure and its definition (#1843).

An invoice's amount paid and balance due, a bill's, what is left of a credit,
an account's balance and an item's count are stored on their rows. The
definition of each is a view (app/db_definitions.py), and triggers in the
database (app/db_triggers.py) keep the rows to it. Python works none of them
out: it changes the rows a figure depends on and then asks `settled` for what
the figures have become.

The rest of this file reads the stored figures and the views side by side and
returns the rows where they differ, which Books Check lists. There are none
unless something wrote to the books without the triggers: a build from before
them, or a tool that turned them off."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app import db_definitions as defs, db_triggers
from app.models.accounts import Account
from app.models.bills import Bill, BillStatus
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.invoices import INVOICE_NOT_POSTED, Invoice
from app.models.items import Item
from app.models.vendor_credits import VendorCredit, VendorCreditStatus

# what the database works out on each row, a status that follows the money too
FIGURES = {
    Invoice: ("amount_paid", "balance_due", "status"),
    Bill: ("amount_paid", "balance_due", "status"),
    CreditMemo: ("amount_applied", "balance_remaining", "status"),
    VendorCredit: ("amount_applied", "balance_remaining", "status"),
    Account: ("balance",),
    Item: ("quantity_on_hand",),
}


def settled(db: Session, *rows) -> None:
    """Write what is pending and read back the figures the database keeps on
    these rows. Call it after changing anything they depend on (an
    allocation, a void, a total, a movement) and before reading one: the
    triggers have changed the row, and the object in the session still holds
    what it held.

    What moved is written to the audit log, as it is when Python changes a
    row: a payment's effect on its invoice is part of the invoice's Activity.
    An account's balance never was."""
    from app.services.audit import log_moved

    before = {
        row: {
            name: row.__dict__[name]
            for name in FIGURES[type(row)]
            if name in row.__dict__
        }
        for row in rows
    }
    db.flush()
    for row, held in before.items():
        db.refresh(row, FIGURES[type(row)])
        if not isinstance(row, Account):
            log_moved(db, row, held)


def posted(db: Session, account_ids) -> None:
    """`settled` for the accounts an entry posted to: the ones the session
    holds are read again when next asked for."""
    from sqlalchemy.orm.util import identity_key

    db.flush()
    for account_id in set(account_ids):
        # by key: an import can hold tens of thousands of objects
        account = db.identity_map.get(identity_key(Account, account_id))
        if account is not None:
            db.expire(account, FIGURES[Account])


def align(db: Session, model, rows=None) -> None:
    """Bring the stored figures of a table to their definition in one
    statement: every row's, or those of `rows`. Rows that agree are not
    written. For books written without the triggers; a row written with them
    is right already."""
    if rows is not None and not rows:
        return
    db.flush()
    sql = db_triggers.settle(
        db.get_bind().dialect.name,
        model.__tablename__,
        ", ".join(str(row.id) for row in rows or ()),
    )
    defs.before_reading(db)
    db.execute(text(sql))
    if rows is not None:
        settled(db, *rows)
        return
    for row in list(db.identity_map.values()):
        if isinstance(row, model):
            db.expire(row, FIGURES[model])


def on_hand_from_movements(db: Session, item: Item) -> None:
    """Set an item's quantity on hand to what its stock movements come to:
    for an item whose tracking is being turned on, whose stored figure was
    typed and never moved by one."""
    db.flush()
    defs.before_reading(db)
    db.execute(
        text(
            "UPDATE items SET quantity_on_hand = (SELECT v.quantity FROM "
            "sbp_item_on_hand v WHERE v.item_id = items.id) WHERE id = :id"
        ),
        {"id": item.id},
    )
    settled(db, item)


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
        where=(Invoice.status.notin_(INVOICE_NOT_POSTED),),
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
