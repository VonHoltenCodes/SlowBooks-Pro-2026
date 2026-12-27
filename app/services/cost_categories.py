"""Cost categories (#1206): grouping, marking up and posting the costs a
company passes through to its customers.

A category in use says three things about a cost billed on an invoice: the
heading it prints under, the markup it starts with, and where it posts. A
line keeps what its category said when the line was saved (the name, the
place and the accounts, columns of ``invoice_lines``), so an invoice reads
and re-posts the same after the category is changed, until its lines are
saved again.

Where a line posts is decided here and nowhere else (``line_parts``): the
invoice's journal entry, the sales figures and the IIF export all read it.

* A billed cost goes to the account of the item its line is on, as every
  line does; or back to the account the cost was entered to, so the expense
  nets to nothing; or to the category's income account.
* Markup goes to the category's markup account; with none, to its income
  account when its costs post there, else to the item's account. That holds
  for a markup line and for markup folded into a cost's own line.
* A line that bills no cost (mileage, printing in the office) has nothing
  to post back to: it goes to its item's account. With no item, and a
  category that has an income account for its costs, it goes there.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.bills import BillLine
from app.models.cost_categories import (
    POST_COST_ACCOUNT,
    POST_INCOME_ACCOUNT,
    CostCategory,
)
from app.models.accounts import Account
from app.models.invoices import InvoiceLine
from app.models.items import Item
from app.models.transactions import TransactionLine
from app.services.accounting import _q
from app.services.terminology import said

ZERO = Decimal("0")


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def active_categories(db: Session) -> dict[int, CostCategory]:
    """The categories in use, by id, in their order."""
    rows = (
        db.query(CostCategory)
        .filter(CostCategory.is_active.is_(True))
        .order_by(CostCategory.sort_order, CostCategory.name, CostCategory.id)
    )
    return {c.id: c for c in rows}


# ── a line's category, settled when it is saved ────────────────────────────


def _links(line) -> list:
    return list(getattr(line, "billed_costs", None) or [])


def _link_key(line) -> frozenset:
    return frozenset(
        (link.bill_line_id, link.transaction_line_id) for link in _links(line)
    )


def _cost(db: Session, link):
    if link.bill_line_id is not None:
        return db.get(BillLine, link.bill_line_id)
    return db.get(TransactionLine, link.transaction_line_id)


def cost_default(active: dict, item: Optional[Item], account: Optional[Account]):
    """The category a cost starts in: its item's, else its account's, when
    that one is in use."""
    for source in (item, account):
        if source is not None and source.cost_category_id in active:
            return source.cost_category_id
    return None


def _line_default(db: Session, active: dict, line) -> Optional[int]:
    """What a line sent with no word of a category gets: the one every cost
    it bills starts in, else its item's."""
    found = set()
    for link in _links(line):
        cost = _cost(db, link)
        if cost is None:
            return None
        item_id = getattr(cost, "item_id", None)
        found.add(
            cost_default(
                active,
                db.get(Item, item_id) if item_id else None,
                db.get(Account, cost.account_id) if cost.account_id else None,
            )
        )
    if found:
        return found.pop() if len(found) == 1 else None
    item = db.get(Item, line.item_id) if line.item_id else None
    return cost_default(active, item, None)


def _stored_match(line, stored: list) -> Optional[InvoiceLine]:
    """The saved line a line sent back without its category is: the one
    billing the same costs, or on the same item with the same words."""
    key = _link_key(line)
    for old in stored:
        if key:
            if _link_key(old) == key:
                return old
        elif (
            not _links(old)
            and old.item_id == line.item_id
            and (old.description or "") == (line.description or "")
        ):
            return old
    return None


def _refuse(status: int, sentence) -> None:
    raise HTTPException(status_code=status, detail=sentence)


def _cost_account(db: Session, n: int, line, category: CostCategory) -> int:
    """The one account the costs of a line were entered to, which a category
    that posts costs back credits."""
    accounts = set()
    for link in _links(line):
        cost = _cost(db, link)
        accounts.add(cost.account_id if cost is not None else None)
    if None in accounts:
        _refuse(
            409,
            said(
                "Line {} bills a cost that names no account, and {} posts "
                "each cost back to its own account. Choose an account on the "
                "bill's line first.",
                n,
                category.name,
            ),
        )
    if len(accounts) > 1:
        _refuse(
            400,
            said(
                "Line {} bills costs entered to different accounts, and {} "
                "posts each cost back to its own account. Put each cost on a "
                "line of its own.",
                n,
                category.name,
            ),
        )
    return accounts.pop()


def _fields(
    category: Optional[CostCategory],
    *,
    markup: bool = False,
    item_id=None,
    cost_account: Optional[int] = None,
    bills_costs: bool = False,
) -> dict:
    """The columns a line in this category is saved with."""
    if category is None:
        return {}
    gross = (
        category.income_account_id if category.posting == POST_INCOME_ACCOUNT else None
    )
    markup_account = category.markup_account_id or gross
    post = None
    if bills_costs:
        post = cost_account if category.posting == POST_COST_ACCOUNT else gross
    elif not markup:
        markup_account = None
        post = None if item_id else gross
    return {
        "cost_category_id": category.id,
        "cost_category_name": category.name,
        "cost_category_order": category.sort_order,
        "is_category_markup": markup,
        "post_account_id": post,
        "markup_account_id": markup_account,
    }


def settle_lines(db: Session, lines, invoice=None) -> list[dict]:
    """The category columns of each line about to be saved, in order; {} for
    a line in none. Refused in a sentence when a line names a category there
    is not, one no longer in use (unless the invoice has it already), or
    markup with no category.

    A line sent without ``cost_category_id`` keeps the category it had on
    the invoice being edited; a new one takes its costs' or its item's. Sent
    as null, it is in none."""
    lines = list(lines or [])
    active = active_categories(db)
    stored = list(invoice.lines) if invoice is not None else []
    had = {ln.cost_category_id for ln in stored if ln.cost_category_id}
    if (
        not active
        and not had
        and not any(
            getattr(ln, "cost_category_id", None)
            or getattr(ln, "is_category_markup", None)
            for ln in lines
        )
    ):
        return [{} for _ in lines]
    unused = list(stored)
    out = []
    for n, line in enumerate(lines, start=1):
        sent = line.model_fields_set
        category_id = line.cost_category_id
        markup = bool(line.is_category_markup)
        if "cost_category_id" not in sent:
            old = _stored_match(line, unused)
            if old is not None:
                unused.remove(old)
                category_id = old.cost_category_id
                if line.is_category_markup is None:
                    markup = bool(old.is_category_markup)
            else:
                category_id = _line_default(db, active, line)
        category = active.get(category_id) if category_id is not None else None
        if category_id is not None and category is None:
            category = db.get(CostCategory, category_id)
            if category is None:
                _refuse(404, f"There is no cost category {category_id}.")
            if category_id not in had:
                _refuse(
                    400,
                    said(
                        "Line {} is in the cost category {}, which is not in "
                        "use. Make it active in Settings, or choose another.",
                        n,
                        category.name,
                    ),
                )
        costs = bool(_links(line))
        if markup and category is None:
            _refuse(
                400,
                f"Line {n} is a category's markup and names no cost category.",
            )
        if markup and costs:
            _refuse(
                400,
                f"Line {n} is a category's markup and bills a cost as well. "
                "Put the cost on a line of its own.",
            )
        out.append(
            _fields(
                category,
                markup=markup,
                item_id=line.item_id,
                bills_costs=costs,
                cost_account=(
                    _cost_account(db, n, line, category)
                    if costs
                    and category is not None
                    and category.posting == POST_COST_ACCOUNT
                    else None
                ),
            )
        )
    return out


def copied_fields(db: Session, line: InvoiceLine) -> dict:
    """The category columns of a copy of a saved line. The copy is a new
    line: its category as it is now, and no cost billed, so nothing of it
    posts back to a cost's account."""
    if not line.cost_category_id:
        return {}
    return _fields(
        db.get(CostCategory, line.cost_category_id),
        markup=bool(line.is_category_markup),
        item_id=line.item_id,
    )


def item_fields(db: Session, lines) -> list[dict]:
    """The category columns of lines made from a schedule or an estimate:
    each line's item's category, when it is in use."""
    active = active_categories(db)
    if not active:
        return [{} for _ in lines]
    out = []
    for line in lines:
        item = db.get(Item, line.item_id) if line.item_id else None
        found = cost_default(active, item, None)
        out.append(_fields(active.get(found), item_id=line.item_id))
    return out


# ── where a line posts ─────────────────────────────────────────────────────


def is_directed(line) -> bool:
    """Whether a saved line posts anywhere but its item's account."""
    return (
        getattr(line, "post_account_id", None) is not None
        or getattr(line, "markup_account_id", None) is not None
    )


def line_parts(line, amount: Decimal) -> list[tuple[Optional[int], Decimal]]:
    """Where a line's amount posts: [(account id, amount)], None standing
    for the account of the line's item (the default income account with no
    item). One part for every line but one that bills a cost with its markup
    folded in, whose two parts may go to two accounts."""
    if not is_directed(line):
        return [(None, amount)]
    if line.is_category_markup:
        return [(line.markup_account_id, amount)]
    costs = _links(line)
    if not costs:
        return [(line.post_account_id, amount)]
    at_cost = min(amount, _q(sum((_d(link.amount) for link in costs), ZERO)))
    markup = _q(amount - at_cost)
    if markup == 0 or line.post_account_id == line.markup_account_id:
        return [(line.post_account_id, amount)]
    return [(line.post_account_id, at_cost), (line.markup_account_id, markup)]


# ── the printed invoice ────────────────────────────────────────────────────


def sections(lines: Iterable) -> Optional[dict]:
    """How an invoice with a line in a category prints: ``own`` the lines in
    none, and ``categories`` each one's heading, lines, markup lines and
    figures, in their order. None when no line is in one, and the invoice
    prints as it always has."""
    lines = list(lines)
    if not any(getattr(ln, "cost_category_id", None) for ln in lines):
        return None
    groups: dict[int, dict] = {}
    own = []
    for line in lines:
        if not line.cost_category_id:
            own.append(line)
            continue
        group = groups.setdefault(
            line.cost_category_id,
            {
                "id": line.cost_category_id,
                "name": line.cost_category_name or "",
                "order": line.cost_category_order or 0,
                "lines": [],
                "markup": [],
                "subtotal": ZERO,
                "total": ZERO,
            },
        )
        amount = _q(_d(line.amount))
        group["total"] += amount
        if line.is_category_markup:
            group["markup"].append(line)
        else:
            group["lines"].append(line)
            group["subtotal"] += amount
    return {
        "own": own,
        "categories": sorted(
            groups.values(), key=lambda g: (g["order"], g["name"].lower(), g["id"])
        ),
    }


# ── the list itself ────────────────────────────────────────────────────────


def in_use(db: Session, category: CostCategory) -> bool:
    """Whether an invoice line, an item or an account names the category."""
    return any(
        db.query(model.id).filter(model.cost_category_id == category.id).first()
        for model in (InvoiceLine, Item, Account)
    )


def check_choice(db: Session, category_id: Optional[int], current=None) -> None:
    """An item's or an account's category: one there is, in use unless it
    is the one the record already has."""
    if category_id is None or category_id == current:
        return
    category = db.get(CostCategory, category_id)
    if category is None:
        _refuse(404, f"There is no cost category {category_id}.")
    if not category.is_active:
        _refuse(
            400,
            said(
                "The cost category {} is not in use. Make it active in "
                "Settings first.",
                category.name,
            ),
        )
