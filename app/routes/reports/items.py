"""Sales by Item and Purchases by Item (#435).

Two reports QuickBooks users look for: what sold, by item, and what was
bought, by item. One row per item for the period with quantity, amount and
an average, plus — on the sales side — COGS, gross margin and margin % for
the items whose stock we track.

Sales rows are the InvoiceLines of non-void invoices (sales receipts
included) less the CreditMemoLines of non-void credit memos, in home
currency; voids are left out as the P&L leaves them. Purchases rows are
BillLines of non-void bills less VendorCreditLines of non-void vendor
credits. Expense lines (Transaction/TransactionLine) carry no item, so
Purchases by Item is bills and vendor credits only.

Only lines that post to an income account count (#435 review): a line
posts to its item's income account, else the default income account (4000),
as the invoice and credit memo journals do; an item pointed at a liability,
an asset or any other non-income account is left out, so the sales total is
the P&L's income from invoices, sales receipts and credit memos. A write-off
credit memo posts to bad debt, not income, and is left out too; so is a
credit memo line of zero or less, which its journal skips. The account is
the item's as it is now: an item re-pointed after a sale reads at its new
account. Income the report cannot show (a journal entry to an income
account, a deposit's income line) is the rest of the P&L's figure. On the
cash basis money received and not yet applied to an invoice is income on
the P&L (Unapplied Cash Payment Income) that no item sold: it has a row of
its own under the items, in the total (W-194).

Amounts are in home currency, each line at its document's booked rate,
rounded per line (contact_balances.home_amount), the conversion the
invoice journal makes (currency.convert_lines). That journal puts any
cent of rounding drift on its largest line, the A/R debit, so the income
lines and these rows agree; only an invoice whose discount makes one
income line larger than its total can land the cent on income instead.

COGS for a tracked item is read from its inventory movements for the
invoices and credit memos in the report: the sale ("invoice", including an
edit that raised the quantity) less an edit that lowered it ("invoice_edit")
and less a credit memo's return ("credit_memo"), each at the cost its
journal entry posted, so the column is the COGS the P&L shows for those
documents. A return puts the cost of what came back on Inventory, off COGS,
as it puts the stock back (inventory_hooks.post_return_for_credit_memo,
#641), so the column nets it as the P&L does.
"""

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.bills import Bill, BillStatus
from app.models.classes import TxnClass
from app.models.contacts import Customer, Vendor
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.invoices import INVOICE_NOT_POSTED, Invoice
from app.models.items import InventoryMovement, Item
from app.models.jobs import Job
from app.models.vendor_credits import (
    VendorCredit,
    VendorCreditStatus,
)
from app.routes.reports import sales_columns
from app.routes.reports._router import router
from app.routes.reports.sales_columns import COLUMNS_QUERY
from app.schemas.common import BIGINT_MAX, BIGINT_MIN
from app.services.accounting import _q
from app.services.contact_balances import home_amount
from app.services.donor_documents import document_label
from app.services.fiscal_year import fiscal_year_start
from app.services.sales_income import line_income
from app.services.terminology import terms_from_db

# The document a line's link opens, by its source type (matches
# bank_register._LINKS; the SPA builds the address from {type, id}).
_LINK_TYPE = {
    "invoice": "invoice",
    "credit_memo": "credit_memo",
    "bill": "bill",
    "vendor_credit": "vendor_credit",
}

_NO_ITEM = "No item"


def _default_dates(db, start_date, end_date):
    """No dates: the fiscal year to date (#444), as the statements default."""
    if not start_date:
        start_date = fiscal_year_start(db, date.today())
    if not end_date:
        end_date = date.today()
    return start_date, end_date


def _require(db: Session, model, obj_id: Optional[int], what: str):
    """The row, or a 404 with a sentence. An unknown narrowing id is a 404,
    not an empty report, so a typo reads as a typo."""
    if obj_id is None:
        return None
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"No {what} with id {obj_id}.")
    return obj


def _dim_ok(line_val, header_val, class_id, job_id) -> bool:
    """The class/job narrowing rule, documented once: a line's own class or
    job wins, else the header's — the rule P&L by Job groups by (_pl_pivot's
    coalesce(line, header)). A filter matches when the resolved value equals
    the wanted id."""
    if class_id is not None:
        if (line_val[0] if line_val[0] is not None else header_val[0]) != class_id:
            return False
    if job_id is not None:
        if (line_val[1] if line_val[1] is not None else header_val[1]) != job_id:
            return False
    return True


def _item_meta(db: Session) -> dict:
    """item_id -> (name, item_type, track_inventory). Looked up once."""
    out = {}
    for it in db.query(Item).all():
        out[it.id] = (it.name, it.item_type.value, bool(it.track_inventory))
    return out


def _posts_to_income(db: Session):
    """A test of whether a sales line posts to an income account
    (sales_income.posts_to_income, the one rule every sales figure reads)."""
    from app.services.sales_income import posts_to_income

    return posts_to_income(db)


# ── The cash basis (#1062) ────────────────────────────────────────────────

# a quantity's share, to the places a line's quantity keeps
_QTY_Q = Decimal("0.0001")


def _basis(db: Session, basis) -> str:
    """The basis the report runs on: `basis`, else the company default."""
    from app.services import cash_basis

    return cash_basis.resolve_basis(db, basis if isinstance(basis, str) else None)


def _cash_sales(db: Session, start_date, end_date, customer_id, to_income):
    """The invoice lines a cash-basis Sales by Item counts (#1062): for each
    invoice its payments recognized income of in the period, [(invoice,
    line, amount, share)], where `amount` is the line's part of what was
    recognized and `share` the part of the invoice that was (for the
    quantity and the cost). What was recognized is read from the cash lines
    the payments wrote (cash_basis.recognized_sales), the ones the cash
    Profit and Loss reads, and spread over the invoice's income lines by
    cash_basis.prorate, the rounding cent on the largest, so an invoice's
    amounts add up to it exactly. A credit memo counts here only when it was
    paid back to the customer, as on the P&L (_cash_refunds)."""
    from app.services import cash_basis

    recognized = {
        inv_id: got["income"]
        for inv_id, got in cash_basis.recognized_sales(db, start_date, end_date).items()
        if got["income"] != 0
    }
    if not recognized:
        return []
    income_of = line_income(db)
    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.lines), joinedload(Invoice.customer))
        .filter(Invoice.id.in_(list(recognized)))
        .order_by(Invoice.date, Invoice.id)
    )
    if customer_id is not None:
        invoices = invoices.filter(Invoice.customer_id == customer_id)
    out = []
    for inv in invoices.all():
        lines = [ln for ln in inv.lines if income_of(ln) is not None]
        pool = [
            {"amount": home_amount(income_of(ln), inv.exchange_rate), "at": i}
            for i, ln in enumerate(lines)
        ]
        total = sum((p["amount"] for p in pool), Decimal("0"))
        if total == 0:
            continue
        got = recognized[inv.id]
        share = got / total
        for part in cash_basis.prorate(pool, got, total):
            out.append((inv, lines[part["at"]], part["amount"], share))
    return out


def _cash_refunds(db: Session, start_date, end_date, customer_id, to_income):
    """The credit memo lines a cash-basis Sales by Item takes back: those of
    each memo paid back to its customer in the period (#1840), [(memo, line,
    amount, share)] as _cash_sales gives an invoice's, both negative. Read
    from the refunds' own cash lines, the ones the cash Profit and Loss
    reads, so the two agree."""
    from app.services import cash_basis

    taken_back = {
        cm_id: got["income"]
        for cm_id, got in cash_basis.refunded_sales(db, start_date, end_date).items()
        if got["income"] != 0
    }
    if not taken_back:
        return []
    memos = (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.lines), joinedload(CreditMemo.customer))
        .filter(CreditMemo.id.in_(list(taken_back)))
        .order_by(CreditMemo.date, CreditMemo.id)
    )
    if customer_id is not None:
        memos = memos.filter(CreditMemo.customer_id == customer_id)
    out = []
    for cm in memos.all():
        lines = [ln for ln in cm.lines if _cm_line_counts(ln, to_income)]
        pool = [
            {"amount": home_amount(ln.amount, None), "at": i}
            for i, ln in enumerate(lines)
        ]
        total = sum((p["amount"] for p in pool), Decimal("0"))
        if total == 0:
            continue
        got = taken_back[cm.id]
        for part in cash_basis.prorate(pool, got, total):
            out.append((cm, lines[part["at"]], part["amount"], got / total))
    return out


# The cash basis's row for money received and not yet applied to an
# invoice (W-194): the cash Profit and Loss counts it as income
# (Unapplied Cash Payment Income) on the payment's date, and no item sold
# it, so it has a row of its own under the items, in the total, and the
# total ties to the cash P&L's income from sales.
UNAPPLIED_ROW = "Payments received, not yet applied"
UNAPPLIED_KEY = "unapplied"


def _unapplied_amount(db, start_date, end_date, customer_id, class_id, job_id):
    """The unapplied row's amount on the cash basis, or None for no row:
    none when nothing is unapplied, and none when the report is narrowed to
    a class or a job, since money not applied to an invoice has neither."""
    if class_id is not None or job_id is not None:
        return None
    from app.services import cash_basis

    got = cash_basis.unapplied_cash_income(db, start_date, end_date)
    if customer_id is not None:
        got = {k: v for k, v in got.items() if k == customer_id}
    total = sum(got.values(), Decimal("0"))
    return total if total != 0 else None


def _unapplied_lines(db, start_date, end_date, customer_id, class_id, job_id):
    """The payments behind the unapplied row, one line each."""
    if class_id is not None or job_id is not None:
        return []
    from app.services import cash_basis

    out = []
    for p, amount in cash_basis.unapplied_cash_payments(db, start_date, end_date):
        if customer_id is not None and p.customer_id != customer_id:
            continue
        out.append(
            {
                "date": p.date.isoformat(),
                "doc_type": "Payment",
                "number": p.reference or p.check_number or "",
                "party": p.customer.name if p.customer else None,
                "description": (
                    "Not applied to an invoice yet"
                    if amount > 0
                    else "Applied to an invoice or refunded"
                ),
                "quantity": None,
                "rate": None,
                "amount": float(amount),
                "link": {"type": "payment", "id": p.id},
            }
        )
    return out


# ── Sales by Item ─────────────────────────────────────────────────────────


def _sales_by_item(
    db: Session,
    start_date: date,
    end_date: date,
    customer_id: Optional[int] = None,
    class_id: Optional[int] = None,
    job_id: Optional[int] = None,
    basis: Optional[str] = None,
) -> dict:
    start_date, end_date = _default_dates(db, start_date, end_date)
    _require(db, Customer, customer_id, "customer")
    _require(db, TxnClass, class_id, "class")
    _require(db, Job, job_id, "job")
    basis = _basis(db, basis)
    meta = _item_meta(db)
    to_income = _posts_to_income(db)

    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.lines))
        .filter(Invoice.date >= start_date, Invoice.date <= end_date)
        .filter(Invoice.status.notin_(INVOICE_NOT_POSTED))
    )
    if customer_id is not None:
        invoices = invoices.filter(Invoice.customer_id == customer_id)
    income_of = line_income(db)
    if basis == "cash":
        sold = _cash_sales(db, start_date, end_date, customer_id, to_income)
        sold += _cash_refunds(db, start_date, end_date, customer_id, to_income)
    else:
        sold = [
            (inv, line, home_amount(income_of(line), inv.exchange_rate), None)
            for inv in invoices.all()
            for line in inv.lines
            if income_of(line) is not None
        ]
    # an invoice's part on the cash basis, for its cost of goods, and the
    # part of a credit memo that was paid back
    shares: dict = {}
    return_shares: dict = {}

    # Per item_id (None groups the no-item lines): quantity, amount, count,
    # and the invoice and credit memo ids behind it (for COGS from movements).
    rows: dict = {}

    def bucket(item_id):
        return rows.setdefault(
            item_id,
            {
                "quantity": Decimal("0"),
                "amount": Decimal("0"),
                # the cash basis's average price is worked from these, the
                # paid part of each line before any rounding
                "exact_quantity": Decimal("0"),
                "exact_amount": Decimal("0"),
                "line_count": 0,
                "inv_ids": set(),
                "cm_ids": set(),
            },
        )

    for inv, line, amount, share in sold:
        if not _dim_ok(
            (line.class_id, line.job_id),
            (inv.class_id, inv.job_id),
            class_id,
            job_id,
        ):
            continue
        b = bucket(line.item_id)
        qty = Decimal(str(line.quantity or 0))
        b["quantity"] += qty if share is None else (qty * share).quantize(_QTY_Q)
        b["amount"] += amount
        if share is not None:
            b["exact_quantity"] += qty * share
            b["exact_amount"] += (
                Decimal(
                    str(
                        (
                            line.amount
                            if isinstance(inv, CreditMemo)
                            else income_of(line)
                        )
                        or 0
                    )
                )
                # a credit memo has no rate of its own: home currency
                * Decimal(str(getattr(inv, "exchange_rate", None) or 1))
                * share
            )
        b["line_count"] += 1
        if line.item_id and isinstance(inv, CreditMemo):
            b["cm_ids"].add(inv.id)
            return_shares[inv.id] = -share
        elif line.item_id:
            b["inv_ids"].add(inv.id)
            if share is not None:
                shares[inv.id] = share

    memos = (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.lines))
        .filter(CreditMemo.date >= start_date, CreditMemo.date <= end_date)
        .filter(CreditMemo.status != CreditMemoStatus.VOID)
        .filter(CreditMemo.is_write_off.isnot(True))
        # nor is an early-payment discount (#664)
        .filter(CreditMemo.discount_payment_id.is_(None))
    )
    if customer_id is not None:
        memos = memos.filter(CreditMemo.customer_id == customer_id)

    for cm in memos.all() if basis != "cash" else []:
        # A credit memo's lines carry no class/job of their own, so the
        # header's is the only value to test against the narrowing.
        if not _dim_ok((None, None), (cm.class_id, cm.job_id), class_id, job_id):
            continue
        for line in cm.lines:
            if not _cm_line_counts(line, to_income):
                continue
            b = bucket(line.item_id)
            b["quantity"] -= Decimal(str(line.quantity or 0))
            b["amount"] -= home_amount(line.amount, None)
            b["line_count"] += 1
            if line.item_id:
                b["cm_ids"].add(cm.id)

    cogs_by_item = _items_cogs(
        db,
        {
            item_id: (b["inv_ids"], b["cm_ids"])
            for item_id, b in rows.items()
            if item_id and meta.get(item_id, (None, None, False))[2]
        },
        shares if basis == "cash" else None,
        return_shares,
    )

    items = []
    for item_id, b in rows.items():
        name, item_type, tracked = (
            meta.get(item_id, (None, None, False))
            if item_id
            else (_NO_ITEM, None, False)
        )
        qty = b["quantity"]
        amount = b["amount"]
        if basis == "cash":
            # The paid part of a quantity is rounded to four places and the
            # paid part of an amount to the cent, for the columns; dividing
            # one rounded figure by the other gave an average a few cents
            # off the only price the item sold at (3 at 1,333.33, a third
            # paid: 1,333.37). The average is the paid part of what the
            # lines billed over the paid part of what they sold, neither
            # rounded first, so it is the price itself.
            exact = b["exact_quantity"]
            avg_price = float(_q(b["exact_amount"] / exact)) if exact != 0 else None
        else:
            avg_price = float(amount / qty) if qty != 0 else None
        cogs = None
        gross_margin = None
        margin_pct = None
        if item_id and tracked:
            cogs = cogs_by_item.get(item_id, Decimal("0"))
            gross_margin = amount - cogs
            margin_pct = float(gross_margin / amount * 100) if amount != 0 else None
        items.append(
            {
                "item_id": item_id,
                "item_name": name or f"Item {item_id}",
                "item_type": item_type,
                "quantity": float(qty),
                "amount": float(amount),
                "average_price": avg_price,
                "cogs": float(cogs) if cogs is not None else None,
                "gross_margin": (
                    float(gross_margin) if gross_margin is not None else None
                ),
                "margin_pct": margin_pct,
                "line_count": b["line_count"],
            }
        )

    # Amount desc, "No item" always last.
    items.sort(key=lambda r: (r["item_id"] is None, -r["amount"]))

    total_quantity = sum(
        (Decimal(str(r["quantity"])) for r in items if r["item_id"] is not None),
        Decimal("0"),
    )
    total_amount = sum((Decimal(str(r["amount"])) for r in items), Decimal("0"))
    # cash basis: money received and not applied to an invoice yet, on its
    # own row outside the items, in the total (W-194)
    unapplied = (
        _unapplied_amount(db, start_date, end_date, customer_id, class_id, job_id)
        if basis == "cash"
        else None
    )
    if unapplied is not None:
        total_amount += unapplied
    total_cogs = sum(
        (Decimal(str(r["cogs"])) for r in items if r["cogs"] is not None),
        Decimal("0"),
    )
    total_margin = sum(
        (
            Decimal(str(r["gross_margin"]))
            for r in items
            if r["gross_margin"] is not None
        ),
        Decimal("0"),
    )

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "basis": basis,
        "customer_id": customer_id,
        "class_id": class_id,
        "job_id": job_id,
        "items": items,
        "unapplied_label": UNAPPLIED_ROW if unapplied is not None else None,
        "unapplied_amount": float(unapplied) if unapplied is not None else None,
        "total_quantity": float(total_quantity),
        "total_amount": float(total_amount),
        "total_cogs": float(total_cogs),
        "total_margin": float(total_margin),
    }


def _sales_by_item_columns(
    db: Session,
    start_date,
    end_date,
    customer_id=None,
    class_id=None,
    job_id=None,
    basis=None,
    columns=None,
) -> dict:
    """Sales by Item as its routes answer it: the report, and with `columns`
    (#1907) each item's Amount by day, week, month or year as well:
    `columns_by`, `columns` (each with its `total`), `amounts` on every row
    and, on the cash basis, `unapplied_amounts` for the row of payments not
    yet applied. The rows and totals are the plain report's
    (sales_columns.spread). An item whose sales net to nothing over the
    period, and so has no row there, has one here when a column holds a
    figure, and so has the unapplied row (money received in one column and
    applied in a later one), so each column adds up."""
    columns = sales_columns.checked(columns)
    if not columns:
        return _sales_by_item(
            db, start_date, end_date, customer_id, class_id, job_id, basis
        )
    start_date, end_date = _default_dates(db, start_date, end_date)

    def figures(d: dict) -> dict:
        out = {i["item_id"]: (i["amount"], i) for i in d["items"]}
        if d.get("unapplied_amount") is not None:
            out[UNAPPLIED_KEY] = (d["unapplied_amount"], None)
        return out

    data, cols, cells, seen = sales_columns.spread(
        db,
        start_date,
        end_date,
        columns,
        lambda through: _sales_by_item(
            db, start_date, through, customer_id, class_id, job_id, basis
        ),
        figures,
        "total_amount",
    )
    have = {i["item_id"] for i in data["items"]}
    for key, row in seen.items():
        if key == UNAPPLIED_KEY or key not in cells or key in have:
            continue
        tracked = row["cogs"] is not None
        data["items"].append(
            {
                **row,
                "quantity": 0.0,
                "amount": 0.0,
                "average_price": None,
                "cogs": 0.0 if tracked else None,
                "gross_margin": 0.0 if tracked else None,
                "margin_pct": None,
                "line_count": 0,
            }
        )
    data["items"].sort(key=lambda r: (r["item_id"] is None, -r["amount"]))
    for item in data["items"]:
        item["amounts"] = sales_columns.amounts(cells, item["item_id"], len(cols))
    if UNAPPLIED_KEY in cells and data.get("unapplied_amount") is None:
        data["unapplied_label"] = UNAPPLIED_ROW
        data["unapplied_amount"] = 0.0
    data["unapplied_amounts"] = (
        sales_columns.amounts(cells, UNAPPLIED_KEY, len(cols))
        if data.get("unapplied_amount") is not None
        else None
    )
    data["columns_by"] = columns
    data["columns"] = cols
    return data


# The movements that carry a sale's COGS: the sale itself (an edit that
# raises the quantity records another "invoice" sale), an edit that lowers
# it ("invoice_edit", inventory_hooks.reconcile_invoice_inventory_delta) and
# a credit memo's return ("credit_memo", post_return_for_credit_memo), which
# puts the cost of what came back on Inventory, off COGS (#641). A void
# ("invoice_void", "credit_memo_void") reverses the whole document, and a
# voided document is not in the report.
_SALE_COGS_SOURCES = ("invoice", "invoice_edit")
_RETURN_COGS_SOURCE = "credit_memo"

# Ids per IN (...) query, under SQLite's bound-parameter limit.
_CHUNK = 500


def _cm_line_counts(line, to_income) -> bool:
    """A credit memo line is income only when its journal took it: an amount
    above zero (create_credit_memo skips the rest) posted to an income
    account."""
    return Decimal(str(line.amount or 0)) > 0 and to_income(line.item_id)


def _items_cogs(
    db: Session,
    ids_by_item: dict,
    shares: Optional[dict] = None,
    return_shares: Optional[dict] = None,
) -> dict:
    """item_id -> COGS, for every tracked item at once: one read of the
    movements of the report's invoices and credit memos (in chunks), not
    each item's whole history. `ids_by_item` maps an item to its
    (invoice ids, credit memo ids). A sale stores a negative quantity at the
    cost it posted (inventory_service.record_sale), an edit's reversal a
    positive one at the sale's cost (reverse_sale) and a return a positive
    one at the cost its entry put back (#641), so −Σ(quantity × unit_cost)
    is the cost of what the documents, as they stand, shipped, each movement
    rounded to the cent its entry posted: sell 5, edit to 3 and take 1 back
    on a credit memo and it is the cost of 2, the P&L's COGS.

    `shares` (the cash basis, #1062) maps an invoice to the part of it its
    payments recognized in the period: a sale's cost counts in that part,
    as the cash P&L prorates the cost of goods with the income.
    `return_shares` is the same for a credit memo: the part paid back."""
    out = {item_id: Decimal("0") for item_id in ids_by_item}
    all_inv_ids = sorted(set().union(*(inv for inv, _cm in ids_by_item.values())))
    all_cm_ids = sorted(set().union(*(cm for _inv, cm in ids_by_item.values())))
    item_ids = list(out)
    for i in range(0, max(len(all_inv_ids), len(all_cm_ids)), _CHUNK):
        wanted = []
        inv_chunk = all_inv_ids[i : i + _CHUNK]
        if inv_chunk:
            wanted.append(
                and_(
                    InventoryMovement.source_type.in_(_SALE_COGS_SOURCES),
                    InventoryMovement.source_id.in_(inv_chunk),
                )
            )
        cm_chunk = all_cm_ids[i : i + _CHUNK]
        if cm_chunk:
            wanted.append(
                and_(
                    InventoryMovement.source_type == _RETURN_COGS_SOURCE,
                    InventoryMovement.source_id.in_(cm_chunk),
                )
            )
        movements = db.query(
            InventoryMovement.item_id,
            InventoryMovement.source_type,
            InventoryMovement.source_id,
            InventoryMovement.quantity,
            InventoryMovement.unit_cost,
        ).filter(or_(*wanted))
        if len(item_ids) <= _CHUNK:
            movements = movements.filter(InventoryMovement.item_id.in_(item_ids))
        for item_id, source_type, source_id, qty, unit_cost in movements:
            if item_id not in out:
                continue
            inv_ids, cm_ids = ids_by_item[item_id]
            behind = cm_ids if source_type == _RETURN_COGS_SOURCE else inv_ids
            if source_id in behind:
                # rounded to the cent as its journal entry is (record_sale,
                # reverse_sale, the return: _q(quantity × unit_cost)), the
                # sign kept
                qty = Decimal(str(qty or 0))
                cost = _q(abs(qty) * Decimal(str(unit_cost or 0)))
                if shares is not None:
                    part = (
                        return_shares or {}
                        if source_type == _RETURN_COGS_SOURCE
                        else shares
                    )
                    cost = cost * part.get(source_id, Decimal("1"))
                out[item_id] += cost if qty < 0 else -cost
    if shares is not None:
        out = {item_id: _q(cost) for item_id, cost in out.items()}
    return out


def _sales_lines(
    db: Session,
    start_date: date,
    end_date: date,
    item_key,
    customer_id: Optional[int] = None,
    class_id: Optional[int] = None,
    job_id: Optional[int] = None,
    basis: Optional[str] = None,
) -> dict:
    """The document lines behind one Sales by Item row, for the drill-down.
    `item_key` is an item id, or None for the "No item" row. On the cash
    basis (#1062) each line is its part of what the period's payments
    recognized of its invoice, as the row counts it."""
    start_date, end_date = _default_dates(db, start_date, end_date)
    _require(db, Customer, customer_id, "customer")
    _require(db, TxnClass, class_id, "class")
    _require(db, Job, job_id, "job")
    basis = _basis(db, basis)
    to_income = _posts_to_income(db)
    if item_key == UNAPPLIED_KEY:
        return {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "basis": basis,
            "item_id": UNAPPLIED_KEY,
            "item_name": _item_title(db, UNAPPLIED_KEY),
            "lines": (
                _unapplied_lines(
                    db, start_date, end_date, customer_id, class_id, job_id
                )
                if basis == "cash"
                else []
            ),
        }
    if basis == "cash":
        return _cash_sales_lines(
            db, start_date, end_date, item_key, customer_id, class_id, job_id, to_income
        )

    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.lines), joinedload(Invoice.customer))
        .filter(Invoice.date >= start_date, Invoice.date <= end_date)
        .filter(Invoice.status.notin_(INVOICE_NOT_POSTED))
    )
    if customer_id is not None:
        invoices = invoices.filter(Invoice.customer_id == customer_id)

    # each row names its document as it prints (document_label): a
    # nonprofit's Pledge, Invoice or Donation Receipt; a business's
    # Invoice or Sales Receipt, as before
    words = terms_from_db(db)
    income_of = line_income(db)
    lines = []
    for inv in invoices.all():
        for line in inv.lines:
            if line.item_id != item_key or income_of(line) is None:
                continue
            if not _dim_ok(
                (line.class_id, line.job_id),
                (inv.class_id, inv.job_id),
                class_id,
                job_id,
            ):
                continue
            lines.append(
                {
                    "date": inv.date.isoformat(),
                    "doc_type": document_label(inv, words),
                    "number": inv.invoice_number,
                    "party": inv.customer.name if inv.customer else None,
                    "description": line.description,
                    "quantity": float(line.quantity or 0),
                    "rate": float(line.rate or 0),
                    "amount": float(home_amount(income_of(line), inv.exchange_rate)),
                    "link": {"type": _LINK_TYPE["invoice"], "id": inv.id},
                }
            )

    memos = (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.lines), joinedload(CreditMemo.customer))
        .filter(CreditMemo.date >= start_date, CreditMemo.date <= end_date)
        .filter(CreditMemo.status != CreditMemoStatus.VOID)
        .filter(CreditMemo.is_write_off.isnot(True))
        # nor is an early-payment discount (#664)
        .filter(CreditMemo.discount_payment_id.is_(None))
    )
    if customer_id is not None:
        memos = memos.filter(CreditMemo.customer_id == customer_id)

    for cm in memos.all():
        if not _dim_ok((None, None), (cm.class_id, cm.job_id), class_id, job_id):
            continue
        for line in cm.lines:
            if line.item_id != item_key or not _cm_line_counts(line, to_income):
                continue
            lines.append(
                {
                    "date": cm.date.isoformat(),
                    "doc_type": "Credit Memo",
                    "number": cm.memo_number,
                    "party": cm.customer.name if cm.customer else None,
                    "description": line.description,
                    "quantity": -float(line.quantity or 0),
                    "rate": float(line.rate or 0),
                    "amount": -float(home_amount(line.amount, None)),
                    "link": {"type": _LINK_TYPE["credit_memo"], "id": cm.id},
                }
            )

    lines.sort(key=lambda line_row: line_row["date"])
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "basis": basis,
        "item_id": item_key,
        "item_name": _item_title(db, item_key),
        "lines": lines,
    }


def _cash_sales_lines(
    db, start_date, end_date, item_key, customer_id, class_id, job_id, to_income
) -> dict:
    words = terms_from_db(db)  # each row's document as it prints
    lines = []
    dates = (db, start_date, end_date, customer_id, to_income)
    for inv, line, amount, share in _cash_sales(*dates) + _cash_refunds(*dates):
        memo = isinstance(inv, CreditMemo)
        if line.item_id != item_key:
            continue
        if not _dim_ok(
            (line.class_id, line.job_id),
            (inv.class_id, inv.job_id),
            class_id,
            job_id,
        ):
            continue
        qty = (Decimal(str(line.quantity or 0)) * share).quantize(_QTY_Q)
        lines.append(
            {
                "date": inv.date.isoformat(),
                "doc_type": "Credit Memo" if memo else document_label(inv, words),
                "number": inv.memo_number if memo else inv.invoice_number,
                "party": inv.customer.name if inv.customer else None,
                "description": line.description,
                "quantity": float(qty),
                "rate": float(line.rate or 0),
                "amount": float(amount),
                "link": {
                    "type": _LINK_TYPE["credit_memo" if memo else "invoice"],
                    "id": inv.id,
                },
            }
        )
    lines.sort(key=lambda line_row: line_row["date"])
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "basis": "cash",
        "item_id": item_key,
        "item_name": _item_title(db, item_key),
        "lines": lines,
    }


# ── Purchases by Item ───────────────────────────────────────────────────────


def _purchases_by_item(
    db: Session,
    start_date: date,
    end_date: date,
    vendor_id: Optional[int] = None,
    class_id: Optional[int] = None,
    job_id: Optional[int] = None,
) -> dict:
    start_date, end_date = _default_dates(db, start_date, end_date)
    _require(db, Vendor, vendor_id, "vendor")
    _require(db, TxnClass, class_id, "class")
    _require(db, Job, job_id, "job")
    meta = _item_meta(db)

    bills = (
        db.query(Bill)
        .options(joinedload(Bill.lines))
        .filter(Bill.date >= start_date, Bill.date <= end_date)
        .filter(Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)))
    )
    if vendor_id is not None:
        bills = bills.filter(Bill.vendor_id == vendor_id)

    rows: dict = {}

    def bucket(item_id):
        return rows.setdefault(
            item_id,
            {"quantity": Decimal("0"), "amount": Decimal("0"), "line_count": 0},
        )

    for bill in bills.all():
        for line in bill.lines:
            if not _dim_ok(
                (line.class_id, line.job_id),
                (bill.class_id, bill.job_id),
                class_id,
                job_id,
            ):
                continue
            b = bucket(line.item_id)
            b["quantity"] += Decimal(str(line.quantity or 0))
            b["amount"] += home_amount(line.amount, bill.exchange_rate)
            b["line_count"] += 1

    credits = (
        db.query(VendorCredit)
        .options(joinedload(VendorCredit.lines))
        .filter(VendorCredit.date >= start_date, VendorCredit.date <= end_date)
        .filter(VendorCredit.status != VendorCreditStatus.VOID)
        # an early-payment discount is no purchase returned (#664), as the
        # customer's is no sale reversed on Sales by Item
        .filter(VendorCredit.discount_bill_payment_id.is_(None))
    )
    if vendor_id is not None:
        credits = credits.filter(VendorCredit.vendor_id == vendor_id)

    for vc in credits.all():
        for line in vc.lines:
            if not _dim_ok(
                (line.class_id, line.job_id),
                (vc.class_id, vc.job_id),
                class_id,
                job_id,
            ):
                continue
            b = bucket(line.item_id)
            b["quantity"] -= Decimal(str(line.quantity or 0))
            b["amount"] -= home_amount(line.amount, None)
            b["line_count"] += 1

    items = []
    for item_id, b in rows.items():
        name, item_type, _ = (
            meta.get(item_id, (None, None, False))
            if item_id
            else (_NO_ITEM, None, False)
        )
        qty = b["quantity"]
        amount = b["amount"]
        items.append(
            {
                "item_id": item_id,
                "item_name": name or f"Item {item_id}",
                "item_type": item_type,
                "quantity": float(qty),
                "amount": float(amount),
                "average_cost": float(amount / qty) if qty != 0 else None,
                "line_count": b["line_count"],
            }
        )

    items.sort(key=lambda r: (r["item_id"] is None, -r["amount"]))

    total_quantity = sum(
        (Decimal(str(r["quantity"])) for r in items if r["item_id"] is not None),
        Decimal("0"),
    )
    total_amount = sum((Decimal(str(r["amount"])) for r in items), Decimal("0"))

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "vendor_id": vendor_id,
        "class_id": class_id,
        "job_id": job_id,
        "items": items,
        "total_quantity": float(total_quantity),
        "total_amount": float(total_amount),
    }


def _purchases_lines(
    db: Session,
    start_date: date,
    end_date: date,
    item_key,
    vendor_id: Optional[int] = None,
    class_id: Optional[int] = None,
    job_id: Optional[int] = None,
) -> dict:
    start_date, end_date = _default_dates(db, start_date, end_date)
    _require(db, Vendor, vendor_id, "vendor")
    _require(db, TxnClass, class_id, "class")
    _require(db, Job, job_id, "job")

    bills = (
        db.query(Bill)
        .options(joinedload(Bill.lines), joinedload(Bill.vendor))
        .filter(Bill.date >= start_date, Bill.date <= end_date)
        .filter(Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)))
    )
    if vendor_id is not None:
        bills = bills.filter(Bill.vendor_id == vendor_id)

    lines = []
    for bill in bills.all():
        for line in bill.lines:
            if line.item_id != item_key:
                continue
            if not _dim_ok(
                (line.class_id, line.job_id),
                (bill.class_id, bill.job_id),
                class_id,
                job_id,
            ):
                continue
            lines.append(
                {
                    "date": bill.date.isoformat(),
                    "doc_type": "Bill",
                    "number": bill.bill_number,
                    "party": bill.vendor.name if bill.vendor else None,
                    "description": line.description,
                    "quantity": float(line.quantity or 0),
                    "rate": float(line.rate or 0),
                    "amount": float(home_amount(line.amount, bill.exchange_rate)),
                    "link": {"type": _LINK_TYPE["bill"], "id": bill.id},
                }
            )

    credits = (
        db.query(VendorCredit)
        .options(joinedload(VendorCredit.lines), joinedload(VendorCredit.vendor))
        .filter(VendorCredit.date >= start_date, VendorCredit.date <= end_date)
        .filter(VendorCredit.status != VendorCreditStatus.VOID)
        # an early-payment discount is no purchase returned (#664), as the
        # customer's is no sale reversed on Sales by Item
        .filter(VendorCredit.discount_bill_payment_id.is_(None))
    )
    if vendor_id is not None:
        credits = credits.filter(VendorCredit.vendor_id == vendor_id)

    for vc in credits.all():
        for line in vc.lines:
            if line.item_id != item_key:
                continue
            if not _dim_ok(
                (line.class_id, line.job_id),
                (vc.class_id, vc.job_id),
                class_id,
                job_id,
            ):
                continue
            lines.append(
                {
                    "date": vc.date.isoformat(),
                    "doc_type": "Vendor Credit",
                    "number": vc.credit_number,
                    "party": vc.vendor.name if vc.vendor else None,
                    "description": line.description,
                    "quantity": -float(line.quantity or 0),
                    "rate": float(line.rate or 0),
                    "amount": -float(home_amount(line.amount, None)),
                    "link": {"type": _LINK_TYPE["vendor_credit"], "id": vc.id},
                }
            )

    lines.sort(key=lambda line_row: line_row["date"])
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "item_id": item_key,
        "item_name": _item_title(db, item_key),
        "lines": lines,
    }


def _item_title(db: Session, item_key) -> str:
    """The name of the row the lines are behind, as its report shows it: the
    view of an item's lines has only the id in its address, and takes its
    title from here (#1790)."""
    if item_key == UNAPPLIED_KEY:
        return UNAPPLIED_ROW
    if item_key is None:
        return _NO_ITEM
    name = db.query(Item.name).filter(Item.id == item_key).scalar()
    return name or f"Item {item_key}"


def _item_key(item_id: Optional[str]):
    """The lines endpoints take item_id=none for the "No item" row; any
    other value is the integer item id."""
    if item_id is None or str(item_id).lower() in ("", "none", "null"):
        return None
    if str(item_id).lower() == UNAPPLIED_KEY:
        return UNAPPLIED_KEY
    try:
        key = int(item_id)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="item_id must be an integer, none or unapplied",
        )
    # an id past a 64-bit integer cannot exist; refused rather than left to
    # overflow the database bind (#855)
    if not BIGINT_MIN <= key <= BIGINT_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"item_id must be between {BIGINT_MIN} and {BIGINT_MAX}",
        )
    return key


# ── Routes ──────────────────────────────────────────────────────────────────

_BASIS_QUERY = Query(
    default=None,
    description="accrual or cash; omitted, the company's default report basis",
)


@router.get("/sales-by-item")
def sales_by_item(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    customer_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    """What sold, by item (#435). See module docstring for the tie to the
    P&L. With `columns`, Amount by day, week, month or year across the
    period (#1907)."""
    return _sales_by_item_columns(
        db, start_date, end_date, customer_id, class_id, job_id, basis, columns
    )


@router.get("/sales-by-item/lines")
def sales_by_item_lines(
    item_id: Optional[str] = Query(default=None),
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    customer_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    """The documents behind one Sales by Item row (item_id=none for No item)."""
    return _sales_lines(
        db,
        start_date,
        end_date,
        _item_key(item_id),
        customer_id,
        class_id,
        job_id,
        basis,
    )


@router.get("/purchases-by-item")
def purchases_by_item(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    vendor_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    """What was bought, by item (#435). Bills and vendor credits only —
    expense lines carry no item."""
    return _purchases_by_item(db, start_date, end_date, vendor_id, class_id, job_id)


@router.get("/purchases-by-item/lines")
def purchases_by_item_lines(
    item_id: Optional[str] = Query(default=None),
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    vendor_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    """The documents behind one Purchases by Item row (item_id=none for No item)."""
    return _purchases_lines(
        db, start_date, end_date, _item_key(item_id), vendor_id, class_id, job_id
    )


# ── PDF / CSV ────────────────────────────────────────────────────────────────


def _filename(report: str, data: dict, ext: str) -> str:
    return f"{report}_{data['start_date']}_{data['end_date']}.{ext}"


def _company_name(db: Session) -> str:
    from app.services.settings_service import get_all_settings

    return get_all_settings(db).get("company_name") or ""


def _csv_download(text: str, filename: str, request: Request):
    from app.routes.csv import _csv_response

    return _csv_response(text, filename, request)


def _pdf_response(sections, db: Session, filename: str):
    from fastapi.responses import Response
    from app.services.pdf_service import generate_report_pdf
    from app.services.settings_service import get_all_settings

    pdf_bytes = generate_report_pdf(sections, get_all_settings(db), landscape=True)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.get("/sales-by-item/pdf")
def sales_by_item_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    customer_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    from app.services.ledger_exports import (
        sales_by_item_grid_sections,
        sales_by_item_sections,
    )

    data = _sales_by_item_columns(
        db, start_date, end_date, customer_id, class_id, job_id, basis, columns
    )
    if data.get("columns_by"):
        return _pdf_response(
            sales_by_item_grid_sections(data),
            db,
            _filename(f"Sales-by-Item-by-{data['columns_by']}", data, "pdf"),
        )
    return _pdf_response(
        sales_by_item_sections(data), db, _filename("Sales-by-Item", data, "pdf")
    )


@router.get("/sales-by-item/csv")
def sales_by_item_csv_route(
    request: Request,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    customer_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    from app.services.ledger_exports import sales_by_item_csv, sales_by_item_grid_csv

    data = _sales_by_item_columns(
        db, start_date, end_date, customer_id, class_id, job_id, basis, columns
    )
    if data.get("columns_by"):
        return _csv_download(
            sales_by_item_grid_csv(data, _company_name(db)),
            _filename(f"Sales-by-Item-by-{data['columns_by']}", data, "csv"),
            request,
        )
    return _csv_download(
        sales_by_item_csv(data, _company_name(db)),
        _filename("Sales-by-Item", data, "csv"),
        request,
    )


@router.get("/purchases-by-item/pdf")
def purchases_by_item_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    vendor_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    from app.services.ledger_exports import purchases_by_item_sections

    data = _purchases_by_item(db, start_date, end_date, vendor_id, class_id, job_id)
    return _pdf_response(
        purchases_by_item_sections(data),
        db,
        _filename("Purchases-by-Item", data, "pdf"),
    )


@router.get("/purchases-by-item/csv")
def purchases_by_item_csv_route(
    request: Request,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    vendor_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    class_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    job_id: Optional[int] = Query(default=None, ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    from app.services.ledger_exports import purchases_by_item_csv

    data = _purchases_by_item(db, start_date, end_date, vendor_id, class_id, job_id)
    return _csv_download(
        purchases_by_item_csv(data, _company_name(db)),
        _filename("Purchases-by-Item", data, "csv"),
        request,
    )
