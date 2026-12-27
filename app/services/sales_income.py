"""What of a sale is income (#1038, W-195).

An item may post to a balance-sheet account: a security deposit invoiced
through an item credits a liability, not income. Such a line is billed and
owed, but it is not a sale, so the sales figures leave it out: the Profit
and Loss (which reads the income accounts), Sales by Item, Income by
Customer, Past Customers' lifetime sales and the analytics' revenue by
customer. A line counts as income when it posts to an income account: its
item's income account, else the default income account (4000), the account
the invoice and credit memo journals credit. The account is the item's as
it is now, as Sales by Item reads it.

An invoice line in a cost category may post elsewhere (#1206): a cost
billed back to its own expense account is not a sale, and the markup folded
into its line is. Such a line keeps its accounts, and what of it is income
is read from them (line_income)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.items import Item


def posts_to_income(db: Session):
    """A test of whether a sales line posts to an income account, by its
    item id (None: a line with no item). Looked up once."""
    from app.services.accounting import get_default_income_account_id
    from app.services.control_accounts import MissingControlAccount

    income = {
        a.id
        for a in db.query(Account.id).filter(Account.account_type == AccountType.INCOME)
    }
    try:
        default_ok = get_default_income_account_id(db) in income
    except MissingControlAccount:
        default_ok = False
    item_ok = {
        it.id: (it.income_account_id in income if it.income_account_id else default_ok)
        for it in db.query(Item.id, Item.income_account_id)
    }
    return lambda item_id: item_ok.get(item_id, default_ok) if item_id else default_ok


def line_income(db: Session):
    """What of an invoice line is income: a reading that gives the line's
    whole amount, the part of it that posts to an income account when a cost
    category sends it to its own accounts (#1206), or None for a line none
    of which is income."""
    from app.services.cost_categories import is_directed, line_parts

    to_income = posts_to_income(db)
    income: dict[int, bool] = {}

    def is_income(account_id, line) -> bool:
        if account_id is None:
            return to_income(line.item_id)
        if account_id not in income:
            acct = db.get(Account, account_id)
            income[account_id] = (
                acct is not None and acct.account_type == AccountType.INCOME
            )
        return income[account_id]

    def read(line):
        if not is_directed(line):
            return line.amount if to_income(line.item_id) else None
        amount = Decimal(str(line.amount or 0))
        parts = [p for acct, p in line_parts(line, amount) if is_income(acct, line)]
        return sum(parts, Decimal("0")) if parts else None

    return read


def _directed(db: Session, *where) -> list[tuple]:
    """[(line, invoice, what of it is not income)]: the invoice lines a cost
    category sends to its own accounts, among those `where` picks."""
    from sqlalchemy import or_

    from app.models.invoices import Invoice, InvoiceLine

    rows = (
        db.query(InvoiceLine, Invoice)
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .filter(
            or_(
                InvoiceLine.post_account_id.isnot(None),
                InvoiceLine.markup_account_id.isnot(None),
            ),
            *where,
        )
        .all()
    )
    if not rows:
        return []
    read = line_income(db)
    out = []
    for line, invoice in rows:
        other = Decimal(str(line.amount or 0)) - Decimal(str(read(line) or 0))
        if other:
            out.append((line, invoice, other))
    return out


def undirected():
    """The invoice lines that post to their item's account: the ones a
    query can judge by the item."""
    from sqlalchemy import and_

    from app.models.invoices import InvoiceLine

    return and_(
        InvoiceLine.post_account_id.is_(None), InvoiceLine.markup_account_id.is_(None)
    )


def directed_non_income_by_customer(db: Session) -> dict[int, Decimal]:
    """{customer id: home amount} of what standing invoices billed through a
    cost category's accounts that is not income (#1206)."""
    from app.models.invoices import INVOICE_NOT_POSTED, Invoice
    from app.services.contact_balances import home_amount

    out: dict[int, Decimal] = {}
    # a draft is not in the books, so its lines are no one's sales yet
    for _line, invoice, other in _directed(
        db, Invoice.status.notin_(INVOICE_NOT_POSTED)
    ):
        out[invoice.customer_id] = out.get(
            invoice.customer_id, Decimal("0")
        ) + home_amount(other, invoice.exchange_rate)
    return out


def non_income_item_ids(db: Session) -> set[int]:
    """The items whose lines post to no income account: an item on a
    balance-sheet (or any other non-income) account, or one with none of
    its own when the default income account is missing or not income.
    Small, so a sales figure can leave their lines out in SQL."""
    to_income = posts_to_income(db)
    return {iid for (iid,) in db.query(Item.id) if not to_income(iid)}


def non_income_accounts(db: Session) -> set[int]:
    """The accounts the items whose lines post to no income account sell
    through (a security deposit's liability): the item's own account, or
    the default income account for one with none when that is not an
    income account. What a sale's line put there is billed but not income
    (W-195, W-205). With them, the accounts a cost category posted billed
    costs back to (#1206)."""
    from app.models.invoices import InvoiceLine
    from app.services.accounting import get_default_income_account_id
    from app.services.control_accounts import MissingControlAccount

    posted_back = {
        aid
        for column in (InvoiceLine.post_account_id, InvoiceLine.markup_account_id)
        for (aid,) in db.query(column)
        .join(Account, Account.id == column)
        .filter(Account.account_type != AccountType.INCOME)
        .distinct()
    }
    bad = non_income_item_ids(db)
    if not bad:
        return posted_back
    out = {
        aid
        for (aid,) in db.query(Item.income_account_id).filter(Item.id.in_(bad))
        if aid is not None
    }
    try:
        default_id = get_default_income_account_id(db)
    except MissingControlAccount:
        default_id = None
    if default_id is not None:
        acct = db.get(Account, default_id)
        if acct is not None and acct.account_type != AccountType.INCOME:
            out.add(default_id)
    return out | posted_back


def non_income_by_invoice(db: Session, invoice_ids) -> dict[int, Decimal]:
    """{invoice id: home amount} of each invoice's lines that post to no
    income account (a security deposit's), each line converted at its
    invoice's booked rate and rounded per line, as the invoice journal
    converts them. An invoice with none is not in the answer. (A line with
    no item posts to the default income account and is income.)"""
    from app.models.invoices import Invoice, InvoiceLine
    from app.services.contact_balances import home_amount

    bad = non_income_item_ids(db)
    ids = list({i for i in invoice_ids if i is not None})
    if not ids:
        return {}
    out: dict[int, Decimal] = {}
    for start in range(0, len(ids), 500):
        for _line, invoice, other in _directed(
            db, InvoiceLine.invoice_id.in_(ids[start : start + 500])
        ):
            out[invoice.id] = out.get(invoice.id, Decimal("0")) + home_amount(
                other, invoice.exchange_rate
            )
        if not bad:
            continue
        rows = (
            db.query(InvoiceLine.invoice_id, InvoiceLine.amount, Invoice.exchange_rate)
            .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
            .filter(InvoiceLine.invoice_id.in_(ids[start : start + 500]))
            .filter(InvoiceLine.item_id.in_(bad), undirected())
        )
        for invoice_id, amount, rate in rows:
            out[invoice_id] = out.get(invoice_id, Decimal("0")) + home_amount(
                amount or 0, rate
            )
    return {k: v for k, v in out.items() if v != 0}
