"""Bill job costs (#1206): put the costs a job ran up on its customer's
invoice, and know which costs have been billed.

A cost is a bill line, or a line of an expense or a credit card charge,
marked billable and on a job. An invoice line may say which costs it bills
and how much of each, at cost (``billed_costs`` on the line); each is one
``invoice_line_costs`` row.
What a cost has left to bill is its amount less its rows, so a cost can be
billed in parts, on one invoice or several, and is never offered past what
is left. A row is a record and never a posting: the invoice line posts as
any line does, to its item's account, and the cost's own posting is not
touched. Voiding the invoice, or saving it without the line, lets the cost
go, and it is offered again.

A bill line's cost is what the bill posted for it: its amount and its
share of the bill's tax (tax on a purchase is part of what the lines cost,
and the job's ledger carries it). An expense's or a card charge's line costs
its debit.

While a cost is billed, the bill, expense or card charge it is on cannot be
voided, and a bill's edit must keep the bill in the company's currency and
the billed line billable, on its job, off stock items, and at no less than
what is billed.

Not offered: a cost with no job, a voided document, a credit, a bill in a
foreign currency, a bill line that bought a stock item (its cost went
into Inventory and is billed when the stock is sold), journal entries, bank
entries and job cost entries. A line that bills a cost is never on a stock
item: at quantity 1 it would sell one from stock.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.bills import Bill, BillLine, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice, InvoiceLine, InvoiceLineCost, InvoiceStatus
from app.models.items import Item
from app.models.jobs import Job
from app.models.transactions import Transaction, TransactionLine
from app.services import imported_pay
from app.services.accounting import _q
from app.services.purchase_posting import spread
from app.services.terminology import AsWritten, Sentence, said, terms_from_db


@dataclass(frozen=True)
class PaidKind:
    """A cost entered already paid: its line is a line of its own entry."""

    void_source: str
    word: str
    prefix: str  # what its entry's description puts before the payee
    bare: Optional[str]  # the description with no payee typed, read as none
    has_vendor: bool  # its entry's source_id is the vendor


PAID_KINDS = {
    "expense": PaidKind("expense_void", "Expense", "Expense: ", None, True),
    "cc_charge": PaidKind(
        "cc_charge_void", "Card charge", "CC Charge: ", "Credit Card Charge", False
    ),
}
ZERO = Decimal("0")


def _d(value) -> Decimal:
    return Decimal(str(value or 0))


def _money(value) -> str:
    return f"{_q(_d(value)):,.2f}"


# ── what is billed ─────────────────────────────────────────────────────────


def _billed(
    db: Session,
    column,
    ids: Iterable[int],
    *,
    exclude_invoice_id: Optional[int] = None,
    as_of: Optional[date] = None,
) -> dict[int, Decimal]:
    """How much of each cost is billed, by the cost's line id. A void
    deletes its invoice's link rows; a draft keeps its own, and they count
    from the day it is posted: until then nothing is billed by it."""
    ids = list(ids)
    if not ids:
        return {}
    out: dict[int, Decimal] = {}
    # in pieces, so a long list never passes the database's parameter limit
    for start in range(0, len(ids), 500):
        q = (
            db.query(column, func.sum(InvoiceLineCost.amount))
            .join(Invoice, Invoice.id == InvoiceLineCost.invoice_id)
            .filter(
                column.in_(ids[start : start + 500]),
                Invoice.status != InvoiceStatus.DRAFT,
            )
        )
        if exclude_invoice_id is not None:
            q = q.filter(InvoiceLineCost.invoice_id != exclude_invoice_id)
        if as_of is not None:
            q = q.filter(Invoice.date <= as_of)
        for line_id, total in q.group_by(column):
            out[line_id] = _q(_d(total))
    return out


def _voided_paid(db: Session, txn_ids: Iterable[int]) -> set[int]:
    """Those of the expenses and card charges named that are voided."""
    ids = list(txn_ids)
    voids = [kind.void_source for kind in PAID_KINDS.values()]
    out: set[int] = set()
    for start in range(0, len(ids), 500):
        rows = db.query(Transaction.source_id).filter(
            Transaction.source_type.in_(voids),
            Transaction.source_id.in_(ids[start : start + 500]),
        )
        out.update(r[0] for r in rows)
    return out


def _is_home(db: Session, doc, home: Optional[str] = None) -> bool:
    """A document in the company's own currency (the first cut bills no
    cost of, and no cost onto, a foreign-currency document). `home` is the
    company's currency when the caller has read it already."""
    code = (getattr(doc, "currency", None) or "").upper()
    if not code:
        return True
    if home is None:
        from app.services.currency import home_currency

        home = home_currency(db)
    return code == home


def _ordered(lines) -> list:
    return sorted(lines, key=lambda x: (x.line_order or 0, x.id))


def costs_with_tax(amounts, tax_amount) -> list[Decimal]:
    """What each line of a bill costs once its share of the bill's tax is
    in: the split the bill's posting makes (purchase_posting.spread), so a
    cost here is the debit the line posted."""
    amounts = [_q(_d(a)) for a in amounts]
    shares = spread(_d(tax_amount), amounts)
    return [_q(a + share) for a, share in zip(amounts, shares)]


def bill_line_costs(bill: Bill) -> dict[int, Decimal]:
    """The cost of each line of the bill, by line id, tax share included."""
    lines = _ordered(bill.lines)
    costs = costs_with_tax([ln.amount for ln in lines], bill.tax_amount)
    return {ln.id: cost for ln, cost in zip(lines, costs)}


def _stock_item(db: Session, item_id) -> Optional[Item]:
    """The item when it is a stock item (its quantity is tracked), else
    None."""
    if item_id is None:
        return None
    item = db.get(Item, item_id)
    return item if item is not None and item.track_inventory else None


def _bill_label(bill: Bill, line: BillLine) -> str:
    return f"Bill {bill.bill_number} line {(line.line_order or 0) + 1}"


def _payee(db: Session, txn: Transaction, vendors: dict) -> str:
    kind = PAID_KINDS[txn.source_type]
    if kind.has_vendor and txn.source_id:
        if txn.source_id not in vendors:
            vendors[txn.source_id] = db.get(Vendor, txn.source_id)
        vendor = vendors[txn.source_id]
        if vendor is not None:
            return vendor.name
    said_on = (txn.description or "").strip()
    return "" if said_on == kind.bare else said_on.removeprefix(kind.prefix).strip()


def _paid_label(txn: Transaction, payee: str) -> str:
    word = PAID_KINDS[txn.source_type].word
    what = f"{word} {txn.reference}" if txn.reference else word
    who = f" to {payee}" if payee else ""
    return f"{what}{who} of {txn.date.isoformat()}"


# ── the costs waiting ──────────────────────────────────────────────────────


def cost_rows(
    db: Session,
    *,
    job_ids: Optional[Iterable[int]] = None,
    customer_id: Optional[int] = None,
    as_of: Optional[date] = None,
    exclude_invoice_id: Optional[int] = None,
    include_billed: bool = False,
) -> list[dict]:
    """The billable costs of the jobs named (or of every job of the
    customer, or of every job), each with its amount, what is billed and
    what is left. Only costs with something left unless ``include_billed``.
    Oldest first. ``as_of`` reads the costs dated on or before it against
    the invoices dated on or before it. ``exclude_invoice_id`` counts what
    that invoice bills as not billed: its own editor's reading."""
    jobs_q = db.query(Job)
    if job_ids is not None:
        wanted = list(job_ids)
        if not wanted:
            return []
        jobs_q = jobs_q.filter(Job.id.in_(wanted))
    if customer_id is not None:
        jobs_q = jobs_q.filter(Job.customer_id == customer_id)
    jobs = {j.id: j for j in jobs_q}
    if not jobs:
        return []
    job_filter = list(jobs)

    rows: list[dict] = []

    bill_job = func.coalesce(BillLine.job_id, Bill.job_id)
    bq = (
        db.query(BillLine, Bill)
        .join(Bill, Bill.id == BillLine.bill_id)
        .filter(
            BillLine.is_billable.is_(True),
            BillLine.amount > 0,
            # a draft posts no cost yet, so it has none to bill on (#1586)
            Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),
            bill_job.in_(job_filter),
        )
    )
    if as_of is not None:
        bq = bq.filter(Bill.date <= as_of)
    from app.services.currency import home_currency

    home = home_currency(db)
    bill_rows = [(ln, b) for ln, b in bq if _is_home(db, b, home)]
    # a line that bought stock is not a job cost: its debit went to Inventory
    item_ids = sorted({ln.item_id for ln, _ in bill_rows if ln.item_id is not None})
    stocked: set[int] = set()
    for start in range(0, len(item_ids), 500):
        stocked.update(
            i
            for (i,) in db.query(Item.id).filter(
                Item.id.in_(item_ids[start : start + 500]),
                Item.track_inventory.is_(True),
            )
        )
    bill_rows = [(ln, b) for ln, b in bill_rows if ln.item_id not in stocked]
    bill_costs: dict[int, dict[int, Decimal]] = {}
    billed = _billed(
        db,
        InvoiceLineCost.bill_line_id,
        [ln.id for ln, _ in bill_rows],
        exclude_invoice_id=exclude_invoice_id,
        as_of=as_of,
    )
    accounts: dict[int, Optional[Account]] = {}

    def account_of(account_id) -> Optional[Account]:
        if account_id is None:
            return None
        if account_id not in accounts:
            accounts[account_id] = db.get(Account, account_id)
        return accounts[account_id]

    def account_name(account_id) -> str:
        acct = account_of(account_id)
        return acct.name if acct is not None else ""

    # the cost category a cost starts in (#1206), its item's or its account's
    from app.services.cost_categories import active_categories, cost_default

    categories = active_categories(db)

    def category_of(account_id, item_id=None) -> Optional[int]:
        if not categories:
            return None
        return cost_default(
            categories,
            db.get(Item, item_id) if item_id is not None else None,
            account_of(account_id),
        )

    for ln, bill in bill_rows:
        if bill.id not in bill_costs:
            bill_costs[bill.id] = bill_line_costs(bill)
        amount = bill_costs[bill.id][ln.id]
        done = min(billed.get(ln.id, ZERO), amount)
        job = jobs[ln.job_id or bill.job_id]
        rows.append(
            {
                "source": "bill",
                "bill_line_id": ln.id,
                "transaction_line_id": None,
                "document_id": bill.id,
                "date": bill.date,
                "vendor_name": bill.vendor.name if bill.vendor else "",
                "number": bill.bill_number or "",
                "label": _bill_label(bill, ln),
                "account_id": ln.account_id,
                "account_name": account_name(ln.account_id),
                "cost_category_id": category_of(ln.account_id, ln.item_id),
                "description": ln.description or "",
                "job_id": job.id,
                "job_name": job.name,
                "customer_id": job.customer_id,
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
                "item_id": ln.item_id,
                "amount": amount,
                "billed": done,
                "unbilled": _q(amount - done),
            }
        )

    txn_job = func.coalesce(TransactionLine.job_id, Transaction.job_id)
    eq = (
        db.query(TransactionLine, Transaction)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type.in_(PAID_KINDS),
            TransactionLine.is_billable.is_(True),
            TransactionLine.debit > 0,
            txn_job.in_(job_filter),
        )
    )
    if as_of is not None:
        eq = eq.filter(Transaction.date <= as_of)
    paid_rows = list(eq)
    voided = _voided_paid(db, {t.id for _, t in paid_rows})
    paid_rows = [(ln, t) for ln, t in paid_rows if t.id not in voided]
    billed = _billed(
        db,
        InvoiceLineCost.transaction_line_id,
        [ln.id for ln, _ in paid_rows],
        exclude_invoice_id=exclude_invoice_id,
        as_of=as_of,
    )
    vendors: dict = {}
    for ln, txn in paid_rows:
        amount = _q(_d(ln.debit))
        done = min(billed.get(ln.id, ZERO), amount)
        job = jobs[ln.job_id or txn.job_id]
        payee = _payee(db, txn, vendors)
        rows.append(
            {
                "source": txn.source_type,
                "bill_line_id": None,
                "transaction_line_id": ln.id,
                "document_id": txn.id,
                "date": txn.date,
                "vendor_name": payee,
                "number": txn.reference or "",
                "label": _paid_label(txn, payee),
                "account_id": ln.account_id,
                "account_name": account_name(ln.account_id),
                "cost_category_id": category_of(ln.account_id),
                "description": imported_pay.for_reader(db, txn, ln.description or ""),
                "job_id": job.id,
                "job_name": job.name,
                "customer_id": job.customer_id,
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
                "item_id": None,
                "amount": amount,
                "billed": done,
                "unbilled": _q(amount - done),
            }
        )

    if not include_billed:
        rows = [r for r in rows if r["unbilled"] > 0]
    rows.sort(
        key=lambda r: (
            r["date"],
            r["source"],
            r["document_id"],
            r["bill_line_id"] or r["transaction_line_id"],
        )
    )
    return rows


def unbilled_report(
    db: Session,
    *,
    customer_id: Optional[int] = None,
    job_id: Optional[int] = None,
    as_of: Optional[date] = None,
    exclude_invoice_id: Optional[int] = None,
) -> dict:
    """Unbilled Job Costs: every job with costs waiting to be billed,
    grouped by customer and job, with each job's total and the total."""
    rows = cost_rows(
        db,
        job_ids=[job_id] if job_id is not None else None,
        customer_id=customer_id,
        as_of=as_of,
        exclude_invoice_id=exclude_invoice_id,
    )
    customers: dict[int, str] = {}
    by_job: dict[int, dict] = {}
    for r in rows:
        cid = r["customer_id"]
        if cid not in customers:
            customer = db.get(Customer, cid)
            customers[cid] = customer.name if customer is not None else ""
        group = by_job.setdefault(
            r["job_id"],
            {
                "customer_id": cid,
                "customer_name": customers[cid],
                "job_id": r["job_id"],
                "job_name": r["job_name"],
                "costs": [],
                "amount": ZERO,
                "billed": ZERO,
                "unbilled": ZERO,
            },
        )
        group["costs"].append(r)
        for key in ("amount", "billed", "unbilled"):
            group[key] = _q(group[key] + r[key])
    groups = sorted(
        by_job.values(),
        key=lambda g: (g["customer_name"].lower(), g["job_name"].lower(), g["job_id"]),
    )
    return {
        "as_of": as_of,
        "jobs": groups,
        "categories": _by_category(db, rows),
        "count": len(rows),
        "total_amount": _q(sum((g["amount"] for g in groups), ZERO)),
        "total_billed": _q(sum((g["billed"] for g in groups), ZERO)),
        "total_unbilled": _q(sum((g["unbilled"] for g in groups), ZERO)),
    }


def _by_category(db: Session, rows: list[dict]) -> list[dict]:
    """The costs by the cost category each starts in (#1206): those in none
    first, then each category in its order, with how many costs and what is
    left to bill. [] when no category is in use."""
    from app.services.cost_categories import active_categories

    categories = active_categories(db)
    if not categories:
        return []
    out = []
    for category in (None, *categories.values()):
        category_id = category.id if category is not None else None
        mine = [r for r in rows if r["cost_category_id"] == category_id]
        if not mine:
            continue
        out.append(
            {
                "cost_category_id": category_id,
                "name": category.name if category is not None else None,
                "count": len(mine),
                "costs": [
                    {
                        "bill_line_id": r["bill_line_id"],
                        "transaction_line_id": r["transaction_line_id"],
                    }
                    for r in mine
                ],
                **{
                    key: _q(sum((r[key] for r in mine), ZERO))
                    for key in ("amount", "billed", "unbilled")
                },
            }
        )
    return out


def unbilled_by_job(
    db: Session,
    *,
    customer_id: Optional[int] = None,
    as_of: Optional[date] = None,
) -> dict:
    """Each job's unbilled cost as of a date, read from the Unbilled Job
    Costs report itself, so a report that shows it beside other figures
    (Job Profitability) can never disagree with that report. ``jobs`` maps
    a job id to its group (names and the unbilled figure); ``total`` is the
    report's own total."""
    report = unbilled_report(db, customer_id=customer_id, as_of=as_of)
    return {
        "jobs": {g["job_id"]: g for g in report["jobs"]},
        "total": report["total_unbilled"],
    }


# ── an invoice bills costs ─────────────────────────────────────────────────


def _sent(line) -> list:
    return list(getattr(line, "billed_costs", None) or [])


def lines_name_costs(lines) -> bool:
    """Whether any line sent says what it bills (an empty list counts: it
    says the line bills no cost)."""
    return any(getattr(ln, "billed_costs", None) is not None for ln in lines or [])


def invoice_bills_costs(db: Session, invoice_id: int) -> bool:
    return (
        db.query(InvoiceLineCost.id)
        .filter(InvoiceLineCost.invoice_id == invoice_id)
        .first()
        is not None
    )


def _refuse(status: int, sentence) -> None:
    raise HTTPException(status_code=status, detail=sentence)


def _locked_cost(db: Session, link) -> tuple[str, object, object]:
    """The cost a link names, its row locked so two invoices saved at once
    cannot both take what is left: ("bill", BillLine, Bill) or ("paid",
    TransactionLine, Transaction). Refused in a sentence when there is no
    such cost, or it cannot be billed."""
    if link.bill_line_id is not None:
        line = (
            db.query(BillLine)
            .filter(BillLine.id == link.bill_line_id)
            .with_for_update()
            .first()
        )
        if line is None:
            _refuse(404, f"There is no bill line {link.bill_line_id} to bill.")
        bill = line.bill
        label = _bill_label(bill, line)
        if bill.status == BillStatus.VOID:
            _refuse(409, said("{} is on a voided bill and cannot be billed.", label))
        if bill.status == BillStatus.DRAFT:
            _refuse(409, said("{} is on a draft bill and cannot be billed yet.", label))
        if not line.is_billable:
            _refuse(
                409,
                said(
                    "{} is not marked billable. Tick Billable on the bill "
                    "line first.",
                    label,
                ),
            )
        if not _is_home(db, bill):
            _refuse(
                409,
                said(
                    "{} is on a bill in another currency, and a cost in "
                    "another currency cannot be billed this way yet. Enter "
                    "it on the invoice as a line of its own.",
                    label,
                ),
            )
        stock = _stock_item(db, line.item_id)
        if stock is not None:
            _refuse(
                409,
                said(
                    "{} bought the stock item {}, so its cost is in "
                    "Inventory and is not a job cost to bill. Put the item "
                    "on the invoice as a line of its own, with the quantity "
                    "sold.",
                    label,
                    stock.name,
                ),
            )
        return "bill", line, bill
    line = (
        db.query(TransactionLine)
        .filter(TransactionLine.id == link.transaction_line_id)
        .with_for_update()
        .first()
    )
    txn = db.get(Transaction, line.transaction_id) if line is not None else None
    if line is None or txn is None or txn.source_type not in PAID_KINDS:
        _refuse(
            404,
            f"There is no expense line {link.transaction_line_id} to bill, and "
            "no card charge line. transaction_line_id is the id of a line of an expense or "
            "a card charge, as the unbilled costs list gives it.",
        )
    label = _paid_label(txn, _payee(db, txn, {}))
    if txn.id in _voided_paid(db, [txn.id]):
        _refuse(409, said("{} is voided and cannot be billed.", label))
    if not line.is_billable or _d(line.debit) <= 0:
        _refuse(
            409,
            said(
                "{} is not marked billable. Change the {} and tick "
                "Billable on its line first.",
                label,
                PAID_KINDS[txn.source_type].word.lower(),
            ),
        )
    return "paid", line, txn


def check_links(
    db: Session,
    *,
    customer_id: int,
    lines,
    currency_is_home: bool,
    invoice_id: Optional[int] = None,
) -> None:
    """Every cost the lines say they bill can be billed on this invoice, or
    the save is refused in a sentence before anything is written.

    A cost must be billable and live, on a job of this customer, and have
    at least the amount asked left to bill (what this invoice itself bills
    now is not counted against it: an edit sends its costs back). A line
    that bills a cost is on the cost's job: left without a job it takes the
    cost's, and another job is refused. Each line's ``job_id`` is set here.
    """
    if not any(_sent(ln) for ln in lines or []):
        return
    if not currency_is_home:
        # its first words in the company's own capitals ("Grant costs",
        # never the dictionary's "Grant Costs"); the boundary words the rest
        _refuse(
            400,
            Sentence(
                AsWritten(f"{terms_from_db(db)('Job')} costs"),
                " are billed on an invoice in the company's own currency. "
                "Take the job costs off this invoice, or enter them as lines "
                "of their own.",
            ),
        )
    asked: dict[tuple[str, int], Decimal] = defaultdict(lambda: ZERO)
    seen: dict[tuple[str, int], tuple[str, Decimal]] = {}
    for n, line in enumerate(lines, start=1):
        if _sent(line):
            stock = _stock_item(db, getattr(line, "item_id", None))
            if stock is not None:
                _refuse(
                    400,
                    said(
                        "Line {} bills a job cost on the stock item {}, "
                        "which would sell one from stock. Bill the cost on "
                        "an item that is not kept in stock.",
                        n,
                        stock.name,
                    ),
                )
        for link in _sent(line):
            kind, cost, doc = _locked_cost(db, link)
            if kind == "bill":
                label = _bill_label(doc, cost)
                job_id = cost.job_id or doc.job_id
                amount = bill_line_costs(doc)[cost.id]
            else:
                label = _paid_label(doc, _payee(db, doc, {}))
                job_id = cost.job_id or doc.job_id
                amount = _q(_d(cost.debit))
            job = db.get(Job, job_id) if job_id is not None else None
            if job is None:
                _refuse(
                    409,
                    said(
                        "{} is on no job, so there is no customer to bill "
                        "it to. Put the cost on a job first.",
                        label,
                    ),
                )
            if job.customer_id != customer_id:
                _refuse(
                    400,
                    said(
                        "{} is a cost of the job {}, which belongs to a "
                        "different customer than this invoice. Bill it on "
                        "an invoice to that job's customer.",
                        label,
                        job.name,
                    ),
                )
            if line.job_id is not None and line.job_id != job.id:
                _refuse(
                    400,
                    said(
                        "Line {} bills {}, a cost of the job {}, and is on "
                        "another job. Leave the line's job empty or set it "
                        "to the cost's job.",
                        n,
                        label,
                        job.name,
                    ),
                )
            line.job_id = job.id
            key = (kind, cost.id)
            asked[key] += _q(_d(link.amount))
            seen[key] = (label, amount)
    bill_ids = [i for kind, i in asked if kind == "bill"]
    paid_ids = [i for kind, i in asked if kind == "paid"]
    billed = {
        **{
            ("bill", k): v
            for k, v in _billed(
                db,
                InvoiceLineCost.bill_line_id,
                bill_ids,
                exclude_invoice_id=invoice_id,
            ).items()
        },
        **{
            ("paid", k): v
            for k, v in _billed(
                db,
                InvoiceLineCost.transaction_line_id,
                paid_ids,
                exclude_invoice_id=invoice_id,
            ).items()
        },
    }
    for key, want in asked.items():
        label, amount = seen[key]
        left = _q(amount - billed.get(key, ZERO))
        if want > left:
            if left <= 0:
                _refuse(
                    409,
                    said(
                        "{} is already billed in full. Take it off this invoice.",
                        label,
                    ),
                )
            _refuse(
                409,
                said(
                    "{} has {} left to bill; {} was asked.",
                    label,
                    _money(left),
                    _money(want),
                ),
            )


def write_links(db: Session, invoice: Invoice, lines, rows: list[InvoiceLine]) -> None:
    """The link rows for the invoice's new lines: ``lines`` are the lines as
    sent (checked by check_links), ``rows`` the InvoiceLine made for each,
    in the same order and flushed."""
    for sent, row in zip(lines, rows):
        for link in _sent(sent):
            db.add(
                InvoiceLineCost(
                    invoice_id=invoice.id,
                    invoice_line_id=row.id,
                    bill_line_id=link.bill_line_id,
                    transaction_line_id=link.transaction_line_id,
                    amount=_q(_d(link.amount)),
                    markup_pct=_d(link.markup_pct),
                )
            )
    db.flush()
    for row in rows:
        db.expire(row, ["billed_costs"])  # read again, now they are written


def release_invoice(db: Session, invoice: Invoice) -> int:
    """The invoice was voided: the costs it billed are free to bill again.
    Each link row is deleted through the session, so the audit log has it."""
    links = (
        db.query(InvoiceLineCost).filter(InvoiceLineCost.invoice_id == invoice.id).all()
    )
    for link in links:
        db.delete(link)
    if links:
        db.flush()
    return len(links)


def refuse_silent_release(db: Session, invoice: Invoice, lines, release: bool) -> None:
    """An edit that resends the lines of an invoice that bills job costs,
    with no line saying what it bills, would let every cost go without
    anyone having asked: an older API client, or a tool that copies the
    lines it read before this field was there. Refused unless the request
    says it means it (``release_billed_costs``)."""
    if lines is None or release or lines_name_costs(lines):
        return
    if not invoice_bills_costs(db, invoice.id):
        return
    # a dict's message does not cross the boundary's rewording, so it is
    # worded here as a plain sentence would be there (a nonprofit's grant)
    raise HTTPException(
        status_code=409,
        detail={
            "code": "billed_costs_missing",
            "message": str.__str__(
                terms_from_db(db).worded(
                    "This invoice bills job costs, and the lines sent do not "
                    "say which. Send each line's billed_costs back as the "
                    "invoice returned them, or send release_billed_costs: true "
                    "to take every job cost off this invoice."
                )
            ),
        },
    )


# ── a billed cost stays as billed ──────────────────────────────────────────


def _invoice_numbers(db: Session, links: list[InvoiceLineCost]) -> str:
    ids = sorted({link.invoice_id for link in links})
    numbers = [
        n
        for (n,) in db.query(Invoice.invoice_number)
        .filter(Invoice.id.in_(ids))
        .order_by(Invoice.id)
    ]
    if len(numbers) == 1:
        return f"invoice {numbers[0]}"
    return "invoices " + ", ".join(numbers[:-1]) + f" and {numbers[-1]}"


def _billed_on(db: Session, links: list[InvoiceLineCost], t=None) -> str:
    """The job page's "billed on" words. A nonprofit's are each document's
    printed name ("pledge 1042", "invoices 1041 and 1042", "invoice 1041
    and pledge 1042"), since a grant's costs can be billed on either; every
    other company's are the invoice numbers, as before."""
    if t is None or not t.is_nonprofit:
        return _invoice_numbers(db, links)
    from app.services.donor_documents import document_label

    ids = sorted({link.invoice_id for link in links})
    named = [
        (document_label(inv, t).lower(), inv.invoice_number)
        for inv in db.query(Invoice).filter(Invoice.id.in_(ids)).order_by(Invoice.id)
    ]
    if len(named) == 1:
        return f"{named[0][0]} {named[0][1]}"
    if len({face for face, _n in named}) == 1:
        numbers = [n for _face, n in named]
        return f"{named[0][0]}s " + ", ".join(numbers[:-1]) + f" and {numbers[-1]}"
    parts = [f"{face} {n}" for face, n in named]
    return ", ".join(parts[:-1]) + f" and {parts[-1]}"


def _bill_links(
    db: Session, bill: Bill, drafts: bool = True
) -> dict[int, list[InvoiceLineCost]]:
    """The invoice lines that name the bill's costs, by bill line. A draft
    invoice's hold the bill in place as any do, so a change to the bill
    never leaves one naming a cost that is gone; `drafts=False` leaves them
    out, for what is billed."""
    ids = [ln.id for ln in bill.lines]
    out: dict[int, list[InvoiceLineCost]] = defaultdict(list)
    if not ids:
        return out
    q = db.query(InvoiceLineCost).filter(InvoiceLineCost.bill_line_id.in_(ids))
    if not drafts:
        q = q.join(Invoice, Invoice.id == InvoiceLineCost.invoice_id).filter(
            Invoice.status != InvoiceStatus.DRAFT
        )
    for link in q:
        out[link.bill_line_id].append(link)
    return out


def _posted_back(db: Session, links: list[InvoiceLineCost], account_id) -> bool:
    """Whether an invoice line of these links credits the account the cost
    was entered to (a cost category that posts costs back, #1206)."""
    if account_id is None:
        return False
    ids = {link.invoice_line_id for link in links}
    return (
        db.query(InvoiceLine.id)
        .filter(InvoiceLine.id.in_(ids), InvoiceLine.post_account_id == account_id)
        .first()
        is not None
    )


def line_posted_back(db: Session, line: TransactionLine, bill_line=None) -> bool:
    """Whether the cost on a ledger line is billed on an invoice that posted
    it back to the line's account: moving it alone would leave the account
    it left with a credit and no cost."""
    q = db.query(InvoiceLineCost)
    if bill_line is not None:
        links = q.filter(InvoiceLineCost.bill_line_id == bill_line.id).all()
    else:
        links = q.filter(InvoiceLineCost.transaction_line_id == line.id).all()
    return bool(links) and _posted_back(db, links, line.account_id)


def bill_void_blocker(db: Session, bill: Bill):
    """The sentence a bill's void is refused with while one of its lines is
    billed to a customer, else None."""
    links = _bill_links(db, bill)
    for line in _ordered(bill.lines):
        if links.get(line.id):
            return said(
                "Line {} of this bill is billed to the customer on {}. Take "
                "it off that invoice, or void the invoice, first.",
                (line.line_order or 0) + 1,
                _invoice_numbers(db, links[line.id]),
            )
    return None


def paid_void_blocker(db: Session, txn: Transaction):
    """The sentence the void of an expense or a card charge (and so its
    change, which voids it and posts another) is refused with while one of
    its lines is billed to a customer, else None."""
    ids = [ln.id for ln in txn.lines]
    if not ids:
        return None
    links = (
        db.query(InvoiceLineCost)
        .filter(InvoiceLineCost.transaction_line_id.in_(ids))
        .all()
    )
    if not links:
        return None
    return said(
        "This {} is billed to the customer on {}. Take it off that "
        "invoice, or void the invoice, first.",
        PAID_KINDS[txn.source_type].word.lower(),
        _invoice_numbers(db, links),
    )


def plan_bill_edit(
    db: Session, bill: Bill, lines, header_job_id, *, tax_amount, currency
) -> list[dict]:
    """A bill's edit rebuilds its lines. Before anything is torn down: the
    bill must stay in the company's currency, and each billed line must
    come back (sent with its id), still billable, on the job it was billed
    for, off stock items, and for no less than what is billed, or the edit
    is refused in a sentence. Returns what `carry_bill_edit` needs to tie
    the links to the rebuilt lines; [] when no line of the bill is billed.

    `lines` are the lines the edit will post, in order (each with an `id`
    when it is a stored line sent back); `header_job_id`, `tax_amount` and
    `currency` the bill's job, tax and currency after the edit."""
    links = _bill_links(db, bill)
    if not links:
        return []
    from app.services.currency import home_currency

    home = home_currency(db)
    if (currency or home).upper() != home:
        first = _ordered(ln for ln in bill.lines if links.get(ln.id))[0]
        _refuse(
            409,
            said(
                "Line {} of this bill is billed to the customer on {}, and "
                "a job cost is billed in the company's own currency, so the "
                "bill stays in {}. Take it off that invoice first.",
                (first.line_order or 0) + 1,
                _invoice_numbers(db, links[first.id]),
                home,
            ),
        )
    new_costs = costs_with_tax(
        [_q(_d(ln.quantity) * _d(ln.rate)) for ln in lines], tax_amount
    )
    position = {
        getattr(ln, "id", None): i
        for i, ln in enumerate(lines)
        if getattr(ln, "id", None) is not None
    }
    plan: list[dict] = []
    for old in _ordered(bill.lines):
        mine = links.get(old.id)
        if not mine:
            continue
        n = (old.line_order or 0) + 1
        where = _invoice_numbers(db, mine)
        if old.id not in position:
            _refuse(
                409,
                said(
                    "Line {} of this bill is billed to the customer on {}, "
                    "so it cannot be removed. Take it off that invoice "
                    "first. (Through the API, send the line back with its "
                    "id.)",
                    n,
                    where,
                ),
            )
        new = lines[position[old.id]]
        if not getattr(new, "is_billable", False):
            _refuse(
                409,
                said(
                    "Line {} of this bill is billed to the customer on {}, "
                    "so it stays billable. Take it off that invoice first.",
                    n,
                    where,
                ),
            )
        was_job = old.job_id or bill.job_id
        now_job = getattr(new, "job_id", None) or header_job_id
        if now_job != was_job:
            _refuse(
                409,
                said(
                    "Line {} of this bill is billed to the customer on {}, "
                    "so it stays on its job. Take it off that invoice "
                    "first.",
                    n,
                    where,
                ),
            )
        stock = _stock_item(db, getattr(new, "item_id", None))
        if stock is not None:
            _refuse(
                409,
                said(
                    "Line {} of this bill is billed to the customer on {}, "
                    "so it cannot be put on the stock item {}. Take it off "
                    "that invoice first.",
                    n,
                    where,
                    stock.name,
                ),
            )
        billed = _q(sum((_d(link.amount) for link in mine), ZERO))
        amount = new_costs[position[old.id]]
        if amount < billed:
            _refuse(
                409,
                said(
                    "Line {} of this bill has {} billed to the customer on "
                    "{}, so it cannot be less than that. Bill less of it on "
                    "that invoice first.",
                    n,
                    _money(billed),
                    where,
                ),
            )
        plan.append(
            {
                "position": position[old.id],
                "account_id": old.account_id,
                "posted_back": _posted_back(db, mine, old.account_id),
                "line": n,
                "where": where,
                "links": [
                    {
                        "invoice_id": link.invoice_id,
                        "invoice_line_id": link.invoice_line_id,
                        "amount": link.amount,
                        "markup_pct": link.markup_pct,
                        "created_at": link.created_at,
                    }
                    for link in mine
                ],
                "rows": mine,
            }
        )
    return plan


def detach_bill_edit(db: Session, plan: list[dict]) -> None:
    """Before the bill's old lines are deleted: their links come off (a
    line a link names cannot be deleted)."""
    for entry in plan:
        for row in entry.pop("rows"):
            db.delete(row)
    if plan:
        db.flush()


def carry_bill_edit(db: Session, bill: Bill, plan: list[dict]) -> None:
    """After the bill's lines are rebuilt: each link goes onto the line now
    in its place."""
    if not plan:
        return
    by_order = {(ln.line_order or 0): ln for ln in bill.lines}
    for entry in plan:
        line = by_order[entry["position"]]
        if entry["posted_back"] and line.account_id != entry["account_id"]:
            db.rollback()  # nothing of the edit is kept
            _refuse(
                409,
                said(
                    "Line {} of this bill is billed to the customer on {}, "
                    "which posted it back to its account, so it stays on that "
                    "account. Take it off that invoice first.",
                    entry["line"],
                    entry["where"],
                ),
            )
        for link in entry["links"]:
            db.add(InvoiceLineCost(bill_line_id=line.id, **link))
    db.flush()


# ── readings for other pages ───────────────────────────────────────────────


def journal_line_states(db: Session, lines, t=None) -> dict[int, dict]:
    """For the job page: which ledger lines are billed, by the ledger
    line's id: {"state": "billed" | "part", "invoices": "invoice 1042"}.
    `lines` are (TransactionLine, Transaction) pairs. An expense's or a card
    charge's line is its own cost. A bill's ledger line is matched to its
    bill line when the
    bill's billable lines and its billable ledger lines pair off one to one
    in order; otherwise it gets no reading. With the company's terms `t`,
    a nonprofit's reading names each document by its printed name
    (_billed_on)."""
    out: dict[int, dict] = {}
    paid_lines = {
        ln.id: ln
        for ln, txn in lines
        if txn.source_type in PAID_KINDS and ln.is_billable
    }
    by_cost: dict[int, list[InvoiceLineCost]] = defaultdict(list)
    ids = list(paid_lines)
    for start in range(0, len(ids), 500):
        for link in (
            db.query(InvoiceLineCost)
            .join(Invoice, Invoice.id == InvoiceLineCost.invoice_id)
            .filter(
                InvoiceLineCost.transaction_line_id.in_(ids[start : start + 500]),
                Invoice.status != InvoiceStatus.DRAFT,
            )
        ):
            by_cost[link.transaction_line_id].append(link)
    for line_id, links in by_cost.items():
        out[line_id] = _state(db, _d(paid_lines[line_id].debit), links, t)

    bill_ids = sorted(
        {
            txn.source_id
            for ln, txn in lines
            if txn.source_type == "bill" and ln.is_billable and txn.source_id
        }
    )
    for bill_id in bill_ids:
        bill = db.get(Bill, bill_id)
        if bill is None:
            continue
        links = _bill_links(db, bill, drafts=False)
        if not links:
            continue
        costs = sorted(
            (ln for ln in bill.lines if ln.is_billable and _d(ln.amount) > 0),
            key=lambda x: (x.line_order or 0, x.id),
        )
        ledger = (
            db.query(TransactionLine)
            .filter(
                TransactionLine.transaction_id == bill.transaction_id,
                TransactionLine.is_billable.is_(True),
                TransactionLine.debit > 0,
            )
            .order_by(TransactionLine.id)
            .all()
        )
        if len(costs) != len(ledger):
            continue
        amounts = bill_line_costs(bill)
        for cost, journal_line in zip(costs, ledger):
            if links.get(cost.id):
                out[journal_line.id] = _state(db, amounts[cost.id], links[cost.id], t)
    return out


def _state(db: Session, amount: Decimal, links: list[InvoiceLineCost], t=None) -> dict:
    billed = _q(sum((_d(link.amount) for link in links), ZERO))
    return {
        "state": "billed" if billed >= _q(amount) else "part",
        "invoices": _billed_on(db, links, t),
        "billed": billed,
    }


def line_is_billed(db: Session, line: TransactionLine, txn: Transaction) -> bool:
    """Whether a ledger line's cost is billed to a customer: an expense's
    or a card charge's line by its own links; a bill's ledger line when any
    line of its bill
    is (the bill's lines, not its ledger lines, hold the record)."""
    if (
        db.query(InvoiceLineCost.id)
        .filter(InvoiceLineCost.transaction_line_id == line.id)
        .first()
        is not None
    ):
        return True
    if txn is not None and txn.source_type == "bill" and txn.source_id:
        return (
            db.query(InvoiceLineCost.id)
            .join(BillLine, BillLine.id == InvoiceLineCost.bill_line_id)
            .filter(BillLine.bill_id == txn.source_id)
            .first()
            is not None
        )
    return False
