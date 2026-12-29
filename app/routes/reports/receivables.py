import html
import logging
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from app.schemas.common import BIGINT_MAX, BIGINT_MIN, StrictModel
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.services.accounting import _q
from app.services.fiscal_year import fiscal_year_start
from app.models.invoices import INVOICE_NOT_POSTED, Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.contacts import Customer
from app.services.contacts import send_addresses
from app.services.pdf_service import (
    generate_statement_pdf,
    generate_collection_letter_pdf,
)
from app.services.settings_service import get_all_settings as get_settings
from app.services.request_utils import content_disposition
from app.services.local_templates import LocalTemplateError
from app.routes.reports import sales_columns
from app.routes.reports._router import router
from app.routes.reports.sales_columns import COLUMNS_QUERY
from app.routes._roles import reads_mail_server_words
from app.services.email_errors import (
    note_for_last_send,
    failed_send_line,
    with_notes,
)
from app.routes._helpers import refuse_unknown_filters

logger = logging.getLogger(__name__)


class CollectionLetterRequest(StrictModel):
    letter_type: str = "30"
    customer_ids: Optional[list[int]] = None
    send_email: bool = False


_AGING_COLS = ("current", "over_30", "over_60", "over_90", "total", "unapplied_credits")


def _aging_row(customer_names: dict, cid: int) -> dict:
    return {
        "customer_name": customer_names.get(cid, "Unknown"),
        "customer_id": cid,
        "current": Decimal(0),
        "over_30": Decimal(0),
        "over_60": Decimal(0),
        "over_90": Decimal(0),
        "total": Decimal(0),
        "unapplied_credits": Decimal(0),
    }


def _customer_labels(db: Session) -> dict[int, str]:
    """Every customer's name for a report row: "Parent: Sub" for a
    sub-customer (#638), so a tenant's row reads under its property."""
    rows = db.query(Customer.id, Customer.name, Customer.parent_customer_id).all()
    names = {cid: name for cid, name, _ in rows}
    return {
        cid: f"{names[pid]}: {name}" if pid in names else name
        for cid, name, pid in rows
    }


@router.get("/ar-aging", dependencies=[Depends(refuse_unknown_filters)])
def ar_aging(as_of_date: date = Query(default=None), db: Session = Depends(get_db)):
    """What each customer owes, by age, in home currency — and net of the
    credits they hold, so the total is what account 1100 says.

    Two gaps made the total disagree with the balance sheet (explore
    2.17.3, W-H9 / F17): a foreign-currency invoice counted at its document
    amount (EUR 850) instead of what it was booked at (USD 935), and money
    a customer paid that was not applied to an invoice was left out
    entirely (unapplied_credits read 0 for everyone)."""
    return ar_aging_report(db, as_of_date or date.today())


@router.get("/ar-aging/csv", dependencies=[Depends(refuse_unknown_filters)])
def ar_aging_csv_route(
    request: Request,
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """The A/R Aging as a spreadsheet (#393): the file the Accountant's
    Package carries, on its own. Always the whole company, as the screen
    is (opened from a customer's page it only highlights their row)."""
    from app.routes.csv import _csv_response
    from app.routes.reports.financial import _company_name
    from app.services.ledger_exports import aging_csv

    data = ar_aging_report(db, as_of_date or date.today())
    name = f"ar-aging_{data['as_of_date']}"
    return _csv_response(
        aging_csv(data, _company_name(db), "ar"), f"{name}.csv", request
    )


@router.get("/ar-aging/pdf", dependencies=[Depends(refuse_unknown_filters)])
def ar_aging_pdf(as_of_date: date = Query(default=None), db: Session = Depends(get_db)):
    """The A/R Aging in the report PDF theme (#808): the as-of date, the
    buckets, a row per customer and the totals, as the screen shows them.
    Always the whole company, as the screen and Save CSV are."""
    from app.routes.reports.financial import _pdf_response
    from app.services.ledger_exports import aging_section
    from app.services.terminology import terms_from_db

    data = ar_aging_report(db, as_of_date or date.today())
    return _pdf_response(
        [aging_section(data, "ar", terms_from_db(db))],
        db,
        f"ar-aging_{data['as_of_date']}.pdf",
    )


def ar_aging_report(db: Session, as_of_date: date) -> dict:
    """The A/R Aging report's figures (see ar_aging). The analytics page's
    aging chart reads these too, so the two cannot disagree."""
    from app.services.contact_balances import home_amount
    from app.services.open_balances import open_invoices_home_as_of

    # What was open on the date, not what is open today: an invoice paid
    # since still counts, so the total is account 1100 on that date.
    invoices = open_invoices_home_as_of(db, as_of_date)

    customer_names = _customer_labels(db)
    # A sub-customer billed with its parent (#638) is on the parent's A/R:
    # its open items age on the parent's row, and the row keeps, under
    # "subs", what each such sub contributed, so the screen can show the
    # sub's balance under the parent without counting it twice. A sub
    # billed on its own has its own row, "Parent: Sub".
    from app.services.sub_customers import billed_with_parent

    routed = billed_with_parent(db)

    aging = {}
    detail: dict[int, dict[int, dict]] = {}

    def rows_for(cid: int) -> list[dict]:
        """The report row the customer's money lands on, and the detail
        row under the parent when it is a sub billed with it."""
        owner = routed.get(cid, cid)
        if owner not in aging:
            aging[owner] = _aging_row(customer_names, owner)
        out = [aging[owner]]
        if owner != cid:
            sub_rows = detail.setdefault(owner, {})
            if cid not in sub_rows:
                sub_rows[cid] = _aging_row(customer_names, cid)
            out.append(sub_rows[cid])
        return out

    held = []  # (customer, amount): what we owe them, beside what they owe
    # At the rate each was booked at, as the ledger carries it.
    for inv, _open_amount, bal in invoices:
        if bal < 0:
            # paid for more than it came to: the customer holds the difference
            held.append((inv.customer_id, -bal))
            continue
        days = (as_of_date - inv.due_date).days if inv.due_date else 0
        for row in rows_for(inv.customer_id):
            if days <= 0:
                row["current"] += bal
            elif days <= 30:
                row["over_30"] += bal
            elif days <= 60:
                row["over_60"] += bal
            else:
                row["over_90"] += bal
            row["total"] += bal

    # Unapplied credit memos. A credit memo credits A/R the moment it is
    # issued, so summing only invoice balances reads HIGHER than account
    # 1100 by every credit not yet applied — the aging and the control
    # account disagree, and the report overstates what customers owe. Found
    # while building the payable-side twin (issue #129); fixed on both sides
    # together so they cannot drift apart again.
    from app.services.open_balances import (
        unapplied_credit_memos_as_of,
        unapplied_payments_as_of,
    )

    held += [
        (cm.customer_id, _q(left))
        for cm, left in unapplied_credit_memos_as_of(db, as_of_date)
    ]
    # ...and payments, or the part of one, not applied to any invoice: they
    # credited A/R in full when received, at the payment's rate.
    held += [
        (p.customer_id, home_amount(left, p.exchange_rate))
        for p, left in unapplied_payments_as_of(db, as_of_date)
    ]
    for cid, amt in held:
        for row in rows_for(cid):
            row["unapplied_credits"] += amt
            # A credit has no due date: it offsets the newest bucket.
            row["current"] -= amt
            row["total"] -= amt

    # A journal line on A/R that names the customer (#897): QuickBooks keeps
    # it as the customer's receivable and an import carries it. The
    # customer's lines that lower what is owed pay its oldest raising ones
    # first (#917), so what is still owed ages from the line it is owed on,
    # and only a payment with nothing left to pay is a credit (offsetting the
    # newest bucket, as a credit memo does).
    from app.services.control_journal_lines import (
        aging_bucket,
        applied,
        receivable_lines,
    )

    for cid, aged in applied(receivable_lines(db, as_of_date, named_only=True)).items():
        for row in rows_for(cid):
            for on, left in aged.open_items:
                row[aging_bucket(as_of_date, on)] += left
                row["total"] += left
            if aged.credit:
                row["unapplied_credits"] += aged.credit
                row["current"] -= aged.credit
                row["total"] -= aged.credit

    _COLS = _AGING_COLS
    items = sorted(aging.values(), key=lambda i: (i["customer_name"] or "").lower())
    totals = {"customer_name": "TOTAL", "customer_id": 0}
    for k in _COLS:
        totals[k] = sum((i[k] for i in items), Decimal(0))
    # Convert Decimals to float for JSON
    for item in items:
        for k in _COLS:
            item[k] = float(item[k])
        subs = sorted(
            detail.get(item["customer_id"], {}).values(),
            key=lambda i: (i["customer_name"] or "").lower(),
        )
        for sub in subs:
            for k in _COLS:
                sub[k] = float(sub[k])
        item["subs"] = subs
    for k in _COLS:
        totals[k] = float(totals[k])

    return {"as_of_date": as_of_date.isoformat(), "items": items, "totals": totals}


_BASIS_QUERY = Query(
    default=None,
    description="accrual or cash; omitted, the company's default report basis",
)


@router.get("/income-by-customer")
def income_by_customer(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    """Income by Customer: what each customer bought in the period, in home
    currency (`income_by_customer_report`). With `columns`, Sales by day,
    week, month or year across the period (#1907)."""
    return _income_by_customer(db, start_date, end_date, basis, columns)


@router.get("/income-by-customer/pdf")
def income_by_customer_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    """Income by Customer in the report PDF theme (W-197), portrait as the
    A/R Aging beside it: the columns and figures the screen shows, the
    period saying the basis. Print is this page (#683). With `columns`
    (#1907) it is the grid, on landscape pages as the P&L's is."""
    from app.routes.reports.financial import _pdf_response
    from app.services.ledger_exports import (
        income_by_customer_grid_sections,
        income_by_customer_sections,
    )
    from app.services.terminology import terms_from_db

    data = _income_by_customer(db, start_date, end_date, basis, columns)
    if data.get("columns_by"):
        return _pdf_response(
            income_by_customer_grid_sections(data, terms_from_db(db)),
            db,
            f"Income-by-Customer-by-{data['columns_by']}"
            f"_{data['start_date']}_{data['end_date']}.pdf",
            landscape=True,
        )
    return _pdf_response(
        income_by_customer_sections(data, terms_from_db(db)),
        db,
        f"Income-by-Customer_{data['start_date']}_{data['end_date']}.pdf",
    )


@router.get("/income-by-customer/csv")
def income_by_customer_csv_route(
    request: Request,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
    columns: Optional[str] = COLUMNS_QUERY,
):
    """Income by Customer as a spreadsheet (W-197), the screen's columns."""
    from app.routes.csv import _csv_response
    from app.routes.reports.financial import _company_name
    from app.services.ledger_exports import (
        income_by_customer_csv,
        income_by_customer_grid_csv,
    )
    from app.services.terminology import terms_from_db

    data = _income_by_customer(db, start_date, end_date, basis, columns)
    if data.get("columns_by"):
        return _csv_response(
            income_by_customer_grid_csv(data, _company_name(db), terms_from_db(db)),
            f"Income-by-Customer-by-{data['columns_by']}"
            f"_{data['start_date']}_{data['end_date']}.csv",
            request,
        )
    return _csv_response(
        income_by_customer_csv(data, _company_name(db), terms_from_db(db)),
        f"Income-by-Customer_{data['start_date']}_{data['end_date']}.csv",
        request,
    )


def _income_by_customer(db: Session, start_date, end_date, basis, columns) -> dict:
    """Income by Customer as its routes answer it: the report, and with
    `columns` (#1907) each customer's Sales by day, week, month or year as
    well: `columns_by`, `columns` (each with its `total`) and, on every
    row, `amounts` across them. The rows and totals are the plain report's
    (sales_columns.spread); a customer whose Sales net to nothing over the
    period, and so has no row there, has one here when a column holds a
    figure, so each column adds up."""
    columns = sales_columns.checked(columns)
    if not columns:
        return income_by_customer_report(db, start_date, end_date, basis)
    if not start_date:
        start_date = fiscal_year_start(db, date.today())
    if not end_date:
        end_date = date.today()
    data, cols, cells, seen = sales_columns.spread(
        db,
        start_date,
        end_date,
        columns,
        lambda through: income_by_customer_report(db, start_date, through, basis),
        lambda d: {i["customer_id"]: (i["total_sales"], i) for i in d["items"]},
        "total_sales",
    )
    have = {i["customer_id"] for i in data["items"]}
    for cid, row in seen.items():
        if cid in cells and cid not in have:
            blank = {k: 0.0 for k in row if k.startswith("total_")}
            data["items"].append({**row, "invoice_count": 0, **blank})
    data["items"].sort(key=lambda i: i["total_sales"], reverse=True)
    for item in data["items"]:
        item["amounts"] = sales_columns.amounts(cells, item["customer_id"], len(cols))
    data["columns_by"] = columns
    data["columns"] = cols
    return data


def income_by_customer_report(db: Session, start_date, end_date, basis=None) -> dict:
    """Income by Customer's figures, for the screen, the PDF and the CSV.

    Sales is income only: the pre-tax lines that post to an income account
    (sales tax is money collected for the state, explore 2.17.3, W-L11, and
    a line on an item that posts to a balance-sheet account, a security
    deposit, is billed but not a sale, W-195), so Sales ties to the Profit
    and Loss's income for the same dates. What such a line billed is Not
    income, beside it. Paid includes money the customer paid in the period
    that is not applied to an invoice yet, and Balance is net of it, so
    Sales + Not income + Tax − Paid = Balance (W-H9).

    On the accrual basis a credit memo dated in the period reduces that
    customer's Sales, Not income and Tax by what it credited (W-198), as it
    reduces the P&L's income on its date; what of it was applied comes off
    Paid (an invoice's Paid counts the credits applied to it) and what is
    still open comes off Balance. A write-off (bad debt, not a sale
    reversed) and an early-payment discount stay what they were: part of
    what settled the invoice.

    On the cash basis (the company default, or `basis=cash`, #1062) a sale
    counts when it is paid and in the proportion paid, as on the cash
    Profit and Loss: Sales and Sales Tax are what the period's payments
    recognized of each invoice, read from their cash lines, and money not
    yet applied to an invoice is income (Unapplied Cash Payment Income).
    Not income is what the period's payments paid of a line that posts to
    no income account (a security deposit, W-205). Paid is the money that
    came in for those, so on the cash basis a row reads Sales + Not income
    + Tax = Paid: the money received in the dates, every part of it in one
    column. Balance there is not part of that sum (W-204): it is what is
    still owed today on the invoices listed, less the money not yet
    applied, and its heading and the report's note say so. A credit memo
    counts for nothing there, as on the cash P&L: no cash came for the
    part it credited, until it is paid back to the customer (#1840). The
    refund then takes that part off Sales, Not income, Tax and Paid.

    The answer carries `row_rule`, the sentence saying which sum a row
    holds on its basis, and `balance_heading`, for the screen, the PDF and
    the CSV."""
    from app.services import cash_basis
    from app.services.contact_balances import home_amount, unapplied_payments
    from app.services.sales_income import non_income_by_invoice

    basis = cash_basis.resolve_basis(db, basis if isinstance(basis, str) else None)
    if not start_date:
        start_date = fiscal_year_start(db, date.today())
    if not end_date:
        end_date = date.today()
    if basis == "cash":
        return _income_by_customer_cash(db, start_date, end_date)

    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.customer))
        .filter(Invoice.date >= start_date, Invoice.date <= end_date)
        .filter(Invoice.status.notin_(INVOICE_NOT_POSTED))
        .all()
    )
    other = non_income_by_invoice(db, [inv.id for inv in invoices])

    by_customer: dict = {}
    for inv in invoices:
        r = _income_row(
            by_customer,
            inv.customer_id,
            inv.customer.full_name if inv.customer else "Unknown",
        )
        rate = inv.exchange_rate
        billed = home_amount(inv.subtotal, rate)
        not_income = other.get(inv.id, Decimal(0))
        r["invoice_count"] += 1
        r["total_sales"] += billed - not_income
        r["total_other"] += not_income
        r["total_tax"] += home_amount(inv.tax_amount, rate)
        r["total_paid"] += home_amount(inv.amount_paid, rate)
        r["total_balance"] += home_amount(inv.balance_due, rate)

    _add_credit_memos(db, by_customer, start_date, end_date)

    unapplied = unapplied_payments(db, start=start_date, end=end_date)
    if unapplied:
        names = {
            c.id: c.full_name
            for c in db.query(Customer).filter(
                Customer.id.in_({p.customer_id for p in unapplied})
            )
        }
        for p in unapplied:
            r = _income_row(
                by_customer, p.customer_id, names.get(p.customer_id, "Unknown")
            )
            r["total_paid"] += p.unapplied_home
            r["total_balance"] -= p.unapplied_home

    _add_direct_income(db, by_customer, start_date, end_date)
    return _income_by_customer_answer(by_customer, start_date, end_date, "accrual")


def _add_credit_memos(db: Session, by_customer: dict, start_date, end_date):
    """The accrual basis's credit memos (W-198): each memo dated in the
    period, not voided, takes its credit off its customer's row: its income
    lines off Sales, its other lines off Not income, its tax off Tax, what
    was applied or refunded (#1840) off Paid and what is still open off
    Balance. Write-offs and early-payment discounts are left out, as Sales by
    Item leaves them."""
    from app.models.credit_memos import CreditMemo, CreditMemoStatus
    from app.services.customer_refunds import CREDIT_MEMO_REFUND, refunded
    from app.services.sales_income import posts_to_income

    memos = (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.customer), joinedload(CreditMemo.lines))
        .filter(CreditMemo.date >= start_date, CreditMemo.date <= end_date)
        .filter(CreditMemo.status != CreditMemoStatus.VOID)
        .filter(CreditMemo.is_write_off.isnot(True))
        .filter(CreditMemo.discount_payment_id.is_(None))
        .all()
    )
    if not memos:
        return
    to_income = posts_to_income(db)
    given_back = refunded(db, CREDIT_MEMO_REFUND, [cm.id for cm in memos])
    for cm in memos:
        r = _income_row(
            by_customer,
            cm.customer_id,
            cm.customer.full_name if cm.customer else "Unknown",
        )
        # the lines its journal debited to income: above zero, on an
        # income account; the rest of its subtotal is Not income
        income = sum(
            (
                _q(Decimal(str(ln.amount or 0)))
                for ln in cm.lines
                if Decimal(str(ln.amount or 0)) > 0 and to_income(ln.item_id)
            ),
            Decimal(0),
        )
        r["total_sales"] -= income
        r["total_other"] -= _q(Decimal(str(cm.subtotal or 0))) - income
        r["total_tax"] -= _q(Decimal(str(cm.tax_amount or 0)))
        r["total_paid"] -= _q(Decimal(str(cm.amount_applied or 0)))
        r["total_paid"] -= given_back.get(cm.id, Decimal(0))
        r["total_balance"] -= _q(Decimal(str(cm.balance_remaining or 0)))


# Money recorded straight to or from a bank or card account, whose lines on
# an income account the P&L reads on both bases: a register entry or a
# bank-feed line added (#1065), Make Deposits' lines for money never
# invoiced (#792, NEW-272), a card charge and an expense.
DIRECT_INCOME_SOURCES = ("bank_entry", "deposit", "cc_charge", "expense")
NO_CUSTOMER = "No customer"


def _add_direct_income(db: Session, by_customer: dict, start_date, end_date):
    """Income recorded with no invoice, straight from the bank (#1065,
    NEW-272): each line of DIRECT_INCOME_SOURCES on an income account, dated
    in the period, is Sales and, being money in the bank already, Paid, on
    either basis: under the customer the line names, else on one row for
    income with no customer, so Sales ties to the P&L's income. A voided
    entry counts for nothing, and money out of the account (a refund) lowers
    both."""
    from app.models.accounts import Account, AccountType
    from app.models.transactions import Transaction, TransactionLine
    from app.services.bank_register import voided_transaction_ids
    from app.services.terminology import terms_from_db

    lines = (
        db.query(TransactionLine, Transaction.id)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(Transaction.source_type.in_(DIRECT_INCOME_SOURCES))
        .filter(Transaction.date >= start_date, Transaction.date <= end_date)
        .filter(Account.account_type == AccountType.INCOME)
        .all()
    )
    if not lines:
        return
    voided = voided_transaction_ids(db, [txn_id for _, txn_id in lines])
    live = [(line, txn_id) for line, txn_id in lines if txn_id not in voided]
    names = {
        c.id: c.full_name
        for c in db.query(Customer).filter(
            Customer.id.in_({line.customer_id for line, _ in live} - {None})
        )
    }
    nobody = terms_from_db(db).text(NO_CUSTOMER)
    for line, _ in live:
        amount = Decimal(str(line.credit or 0)) - Decimal(str(line.debit or 0))
        if line.customer_id is None:
            r = _income_row(by_customer, None, nobody)
        else:
            r = _income_row(
                by_customer, line.customer_id, names.get(line.customer_id, "Unknown")
            )
        r["total_sales"] += amount
        r["total_paid"] += amount


def _income_by_customer_answer(by_customer: dict, start_date, end_date, basis: str):
    items = sorted(by_customer.values(), key=lambda x: x["total_sales"], reverse=True)
    money = ("total_sales", "total_other", "total_tax", "total_paid", "total_balance")
    grand = {k: sum((i[k] for i in items), Decimal(0)) for k in money}
    for item in items:
        for k in money:
            item[k] = float(item[k])

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "basis": basis,
        "items": items,
        **{k: float(v) for k, v in grand.items()},
        **income_by_customer_rule(
            basis, any(i["total_other"] for i in items) or bool(grand["total_other"])
        ),
    }


def income_by_customer_rule(basis: str, with_other: bool = True) -> dict:
    """What a row of Income by Customer adds up to on its basis (W-204), and
    the Balance column's heading. On accrual the row runs from what was
    billed to what is left: Sales + Not income + Sales Tax − Paid =
    Balance. On cash it is the money received in the dates: Sales + Not
    income + Sales Tax = Paid, and Balance, what is still owed today on
    the invoices listed less the money not yet applied, stands apart.
    `with_other`: the report has a Not income column (only when the
    period has some), so the sentence names it.

    The sentences say "the documents counted", the count column: it
    counts invoices and sales receipts alike (on a nonprofit pledges,
    program-fee invoices and donations), so no one kind's name is true of
    every row, and "invoices" would read "pledges" on a nonprofit."""
    parts = "Sales + Not income + Sales Tax" if with_other else "Sales + Sales Tax"
    if basis == "cash":
        return {
            "balance_heading": "Balance owed now",
            "row_rule": (
                f"Cash basis: on every row {parts} = Paid, the money received "
                "in these dates. Balance owed now is what is still owed today "
                "on the documents counted, less money received and not yet "
                "applied; it is not part of that sum."
            ),
        }
    return {
        "balance_heading": "Balance",
        "row_rule": (
            f"On every row {parts} − Paid = Balance: what the documents "
            "counted and the credit memos in these dates billed and credited, "
            "less what has been paid or credited on them and money not yet "
            "applied."
        ),
    }


def _income_row(by_customer: dict, cid, name) -> dict:
    if cid not in by_customer:
        by_customer[cid] = {
            "customer_id": cid,
            "customer_name": name,
            "invoice_count": 0,
            "total_sales": Decimal(0),
            "total_other": Decimal(0),
            "total_tax": Decimal(0),
            "total_paid": Decimal(0),
            "total_balance": Decimal(0),
        }
    return by_customer[cid]


def _income_by_customer_cash(db: Session, start_date: date, end_date: date) -> dict:
    """Income by Customer on the cash basis (#1062): see income_by_customer."""
    from app.services import cash_basis
    from app.services.contact_balances import home_amount

    recognized = cash_basis.recognized_sales(db, start_date, end_date)
    by_customer: dict = {}
    if recognized:
        invoices = (
            db.query(Invoice)
            .options(joinedload(Invoice.customer))
            .filter(Invoice.id.in_(list(recognized)))
            .all()
        )
        for inv in invoices:
            got = recognized[inv.id]
            other = got.get("other", Decimal(0))
            if got["income"] == 0 and got["tax"] == 0 and other == 0:
                continue
            name = inv.customer.full_name if inv.customer else "Unknown"
            r = _income_row(by_customer, inv.customer_id, name)
            r["invoice_count"] += 1
            r["total_sales"] += got["income"]
            # the paid part of a line on an item that posts to no income
            # account (a security deposit, W-205): received, not income
            r["total_other"] += other
            r["total_tax"] += got["tax"]
            r["total_paid"] += got["income"] + other + got["tax"]
            r["total_balance"] += home_amount(inv.balance_due, inv.exchange_rate)
    taken_back = cash_basis.refunded_sales(db, start_date, end_date)
    if taken_back:
        from app.models.credit_memos import CreditMemo

        for cm in (
            db.query(CreditMemo)
            .options(joinedload(CreditMemo.customer))
            .filter(CreditMemo.id.in_(list(taken_back)))
        ):
            got = taken_back[cm.id]
            name = cm.customer.full_name if cm.customer else "Unknown"
            r = _income_row(by_customer, cm.customer_id, name)
            r["total_sales"] += got["income"]
            r["total_other"] += got["other"]
            r["total_tax"] += got["tax"]
            r["total_paid"] += got["income"] + got["other"] + got["tax"]
    unapplied = cash_basis.unapplied_cash_income(db, start_date, end_date)
    if unapplied:
        names = {
            c.id: c.full_name
            for c in db.query(Customer).filter(Customer.id.in_(list(unapplied)))
        }
        for cid, amount in unapplied.items():
            r = _income_row(by_customer, cid, names.get(cid, "Unknown"))
            r["total_sales"] += amount
            r["total_paid"] += amount
            r["total_balance"] -= amount
    _add_direct_income(db, by_customer, start_date, end_date)
    return _income_by_customer_answer(by_customer, start_date, end_date, "cash")


def statement_activity(
    db: Session, customer: Customer, as_of_date: date, source=None
) -> dict:
    """A customer statement's lines: invoices, payments and credit memos
    dated up to `as_of_date`, interleaved in date order with the balance
    after each one, and the totals.

    The statement used to list every invoice, then every payment, so the
    running balance followed no order a customer could check against their
    own records, and its Description column printed the invoice's notes —
    internal text, or the "Thank you for your business" footer (explore
    2.17.3, W-L9). A voided payment was also subtracted, and credit memos
    were left out, so Balance Due could disagree with the customer's
    balance. Each line now describes the document itself: when an invoice
    is due and its PO number; how a payment was made and which invoices it
    paid; what a credit memo was applied to.

    Amounts are in home currency, as A/R Aging and the customer's balance
    are: a foreign-currency invoice at the rate it was booked at, and a
    payment at what it took off A/R (each part applied to an invoice at
    that invoice's rate, the rest at the payment's own). A EUR 850.00
    invoice was summed as 850 dollars beside the dollar ones (explore
    2.17.3, A11). A foreign line names its own amount ("EUR 850.00").

    A journal line on Accounts Receivable that names the customer is a line
    too (#1843): the customer's balance and the A/R Aging count it, and the
    statement left it out. Dated to the end of time, the ending balance is
    sbp_customer_balance, the customer's own and those of the sub-customers
    billed with it.

    Each line also says which document it opens (`kind`, `document_id`), for
    the customer page's Account History (#1391): a refund and a returned
    check open the payment or credit memo they are about. `memo` is a
    journal entry's own words, for that page and not for the customer.

    `source` is where the documents come from: the database, or a whole
    company read at once (StatementSource) by a caller going through every
    customer."""
    from app.services.contact_balances import home_amount
    from app.services.customer_refunds import CREDIT_MEMO_REFUND, PAYMENT_REFUND
    from app.services.donor_documents import document_label
    from app.services.statement_source import StatementSource

    source = source or StatementSource(db, as_of_date)
    words = source.words
    home = source.home

    # A parent's statement carries the documents of the sub-customers
    # billed with it (#638), each line naming the sub; a sub's own
    # statement is its own activity.
    subs = source.subs(customer.id)
    on_statement = [customer.id] + list(subs)
    ours = set(on_statement)

    def who(doc) -> list[str]:
        """The sub's name opens the line's description on the parent's
        statement; a line of the customer's own says nothing; a payment
        or credit of someone else that relieved an invoice of the
        customer's own (the parent's, on a sub-customer's own statement)
        says whose it is."""
        name = subs.get(doc.customer_id)
        if name:
            return [name]
        if doc.customer_id not in ours:
            payer = doc.customer
            return [
                f"from {payer.full_name if payer is not None else 'another customer'}"
            ]
        return []

    def foreign(doc) -> str:
        """The document's currency code when it is not the home currency."""
        code = (doc.currency or "").strip().upper()
        return code if code and code != home else ""

    invoices = source.invoices(on_statement)
    later_fees = source.later_fees([inv.id for inv in invoices])
    # The payment and credit lines are built from what relieved the
    # statement's invoices (#638 review): the allocations and credit
    # applications on the invoices of the customers on the statement,
    # whoever paid (a parent's payment, on a sub-customer's own statement),
    # plus the statement customers' own payments and credit memos, applied
    # elsewhere or not at all. The balance follows what relieved these
    # invoices, as the customer's balance and A/R Aging do. For a customer
    # with no sub-customers every allocation of its payments is on its own
    # invoices, and the statement reads as it always did.
    #
    # Two rules keep the history where it belongs once a tenant has moved
    # (2.31.1 gate, W-58; a sub-customer is moved, or billed on its own,
    # only when none of its parent's money sits on an open invoice):
    #
    # * The customer's own payment or credit memo applied to an invoice
    #   not on this statement (a former tenant's, or a tenant billed on
    #   its own, the shape the IIF import makes when it allocates a
    #   payment by invoice number) is listed as a pair: the payment, and
    #   the invoice it paid, named "for Unit 1: #1001", at what this
    #   customer's money relieved on it. The former parent's statement
    #   keeps what it paid, and its balance is unchanged.
    # * A billed sub-customer's invoice is carried net of what a customer
    #   off the statement (its former parent) relieved on it, and not at
    #   all once that money covered it; that customer's payments and
    #   credits are not lines. The new parent's statement does not carry
    #   the old parent's payments or the invoices they relieved. The
    #   customer's own invoices show every payer, as they always did.
    payments = source.payments(on_statement)
    memos = source.memos(on_statement)

    # What was paid back to the statement's customers of their own payments
    # and credit memos (#1840): a line of its own on the day the money went
    # out, raising the balance the credit had lowered.
    def paid_back(kind, docs) -> dict[int, list]:
        return source.refunds(kind, [d.id for d in docs if d.customer_id in ours])

    payment_refunds = paid_back(PAYMENT_REFUND, payments)
    memo_refunds = paid_back(CREDIT_MEMO_REFUND, memos)
    # the payments the bank had returned by then (#1841): each keeps its line,
    # and the return is one of its own that takes it back
    returns = source.returns([p.id for p in payments])
    # the journal lines each is applied to (#1288): the entries are lines of
    # their own here and the payment is listed whole, so only its words differ
    on_ledger = source.on_ledger([p.id for p in payments])

    def numbers(docs):
        return ", ".join(f"#{d.invoice_number}" for d in docs if d is not None)

    def relief(application) -> Decimal:
        """What the allocation (or credit application) took off A/R, in
        home currency: at the invoice's rate, as its journal did."""
        return home_amount(application.amount, application.invoice.exchange_rate)

    def listed(doc, applications) -> list:
        """The allocations (or credit applications) of ``doc`` this
        statement lists: every one of the statement customers' own
        (those on invoices not here are paired with the invoice), and of
        anyone else's only those on the customer's own invoices."""
        if doc.customer_id in ours:
            return [a for a in applications if a.invoice is not None]
        return [
            a
            for a in applications
            if a.invoice is not None and a.invoice.customer_id == customer.id
        ]

    # what a customer off the statement relieved on a billed sub's invoice
    outside_relief: dict[int, Decimal] = {}
    for doc, applications in [(p, p.allocations) for p in payments] + [
        (cm, cm.applications) for cm in memos
    ]:
        if doc.customer_id in ours:
            continue
        if isinstance(doc, Payment) and doc.id in returns:
            continue
        for a in applications:
            if a.invoice is not None and a.invoice.customer_id in subs:
                outside_relief[a.invoice.id] = outside_relief.get(
                    a.invoice.id, Decimal(0)
                ) + relief(a)
    # the invoices not on the statement that the statement customers' own
    # money relieved, with how much of it: the pairs
    paired: dict[int, tuple] = {}

    def pair(application) -> None:
        inv = application.invoice
        if inv.customer_id in ours or inv.status == InvoiceStatus.VOID:
            return
        _, so_far = paired.get(inv.id, (inv, Decimal(0)))
        paired[inv.id] = (inv, so_far + relief(application))

    events = []
    invoiced = Decimal(0)
    # Retainage the customer's invoices hold back (a pay application's, #555),
    # less what later invoices released: owed, but not yet due, so it sits
    # apart from the amount due and the amount due is what A/R Aging says.
    retainage = Decimal(0)
    for inv in invoices:
        held = home_amount(inv.retainage_held, inv.exchange_rate)
        released = home_amount(inv.retainage_released, inv.exchange_rate)
        retainage += held - released
        # billed now: the invoice's total less the retainage it holds back,
        # plus any it releases (what its journal entry put on A/R)
        # and without a late fee added to it after the statement's day
        total = Decimal(str(inv.total or 0)) - later_fees.get(inv.id, Decimal(0))
        amount = home_amount(total, inv.exchange_rate) - held + released
        outside = outside_relief.get(inv.id, Decimal(0))
        if outside:
            amount -= outside
            if amount == 0:
                continue  # covered by money off this statement: not its business
        code = foreign(inv)
        parts = who(inv)
        if code:
            parts.append(f"{code} {total:,.2f}")
        if inv.po_number:
            parts.append(f"PO {inv.po_number}")
        if inv.due_date:
            parts.append(f"Due {inv.due_date.strftime('%b %d, %Y')}")
        if held:
            parts.append(f"${held:,.2f} retainage held")
        if released:
            parts.append(f"${released:,.2f} retainage released")
        invoiced += amount
        events.append(
            (
                inv.date,
                0,
                inv.id,
                {
                    "kind": "invoice",
                    "document_id": inv.id,
                    "date": inv.date,
                    "type": document_label(inv, words),
                    "number": inv.invoice_number,
                    "description": " · ".join(parts),
                    "amount": amount,
                    "currency": code or None,
                },
            )
        )
    refunded = Decimal(0)

    def add_refunds(kind, doc, refunds, of_what: str) -> None:
        nonlocal refunded
        for r in refunds:
            refunded += r.amount
            events.append(
                (
                    r.date,
                    3,
                    r.id,
                    {
                        "kind": kind,
                        "document_id": doc.id,
                        "date": r.date,
                        "type": "Refund",
                        "number": r.reference,
                        "description": " · ".join(who(doc) + [of_what]),
                        "amount": r.amount,
                        "currency": None,
                    },
                )
            )

    received = Decimal(0)
    sent_back = Decimal(0)
    for p in payments:
        code = foreign(p)
        own = p.customer_id in ours
        here = listed(p, p.allocations)
        applied = sum((Decimal(str(a.amount)) for a in p.allocations), Decimal(0))
        left = Decimal(str(p.amount)) - applied if own else Decimal(0)
        if not here and left <= 0:
            # relieved nothing on this statement
            continue
        # What the payment took off this statement's A/R, in home
        # currency, as its journal entry and any later apply did: each
        # part applied to an invoice at that invoice's rate, the
        # customer's own unapplied remainder at the payment's rate.
        relieved = sum((relief(a) for a in here), Decimal(0))
        if left > 0:
            relieved += home_amount(left, p.exchange_rate)
        received += relieved
        for a in here:
            pair(a)
        if p.id in returns:
            # what it had taken off this statement is owed again; an invoice
            # listed beside it as a pair is owed on its own customer's
            again = relieved - sum(
                (
                    relief(a)
                    for a in here
                    if a.invoice.customer_id not in ours
                    and a.invoice.status != InvoiceStatus.VOID
                ),
                Decimal(0),
            )
            if again:
                sent_back += again
                day = p.date.strftime("%b %d, %Y")
                events.append(
                    (
                        returns[p.id].date,
                        3,
                        returns[p.id].id,
                        {
                            "kind": "payment",
                            "document_id": p.id,
                            "date": returns[p.id].date,
                            "type": "Returned Check",
                            "number": p.check_number or p.reference or "",
                            "description": " · ".join(
                                who(p) + [f"the payment of {day}, returned by the bank"]
                            ),
                            "amount": again,
                            "currency": None,
                        },
                    )
                )
        parts = who(p)
        if code:
            parts.append(f"{code} {Decimal(str(p.amount)):,.2f}")
        if p.method:
            parts.append(p.method)
        paid = numbers(a.invoice for a in here)
        if paid:
            parts.append(f"applied to {paid}")
        settles = on_ledger.get(p.id, []) if own else []
        for a in settles:
            entry = f"journal entry {a.reference}" if a.reference else "a journal entry"
            parts.append(f"${a.amount:,.2f} applied to {entry}")
        given_back = payment_refunds.get(p.id, [])
        add_refunds(
            "payment",
            p,
            given_back,
            f"of the payment of {p.date.strftime('%b %d, %Y')}",
        )
        back = sum((r.amount for r in given_back), Decimal(0))
        if back:
            parts.append(f"${back:,.2f} refunded")
            left -= back
        left -= sum((a.amount for a in settles), Decimal(0))
        if p.id in returns:
            left = Decimal(0)  # no credit of theirs any more
        if left > 0:
            left_text = f"{code} {left:,.2f}" if code else f"${left:,.2f}"
            parts.append(
                words.text(f"{left_text} not applied to an invoice yet")
                if paid or back or settles
                else words.text("not applied to an invoice yet")
            )
        events.append(
            (
                p.date,
                1,
                p.id,
                {
                    "kind": "payment",
                    "document_id": p.id,
                    "date": p.date,
                    "type": "Payment",
                    "number": p.check_number or p.reference or "",
                    "description": " · ".join(parts),
                    "amount": -relieved,
                    "currency": code or None,
                },
            )
        )
    credited = Decimal(0)
    for cm in memos:
        here = listed(cm, cm.applications)
        if cm.customer_id in ours:
            # the customer's own credit, whole: what it took off invoices,
            # here or paired, plus what is still unapplied
            amount = Decimal(str(cm.total or 0))
        else:
            amount = sum((Decimal(str(a.amount)) for a in here), Decimal(0))
        if amount == 0:
            continue
        credited += amount
        add_refunds(
            "credit_memo",
            cm,
            memo_refunds.get(cm.id, []),
            f"of credit memo {cm.memo_number}",
        )
        for a in here:
            pair(a)
        applied_to = numbers(a.invoice for a in here)
        events.append(
            (
                cm.date,
                2,
                cm.id,
                {
                    "kind": "credit_memo",
                    "document_id": cm.id,
                    "date": cm.date,
                    "type": "Credit Memo",
                    "number": cm.memo_number,
                    "description": " · ".join(
                        who(cm)
                        + [f"applied to {applied_to}" if applied_to else "credit"]
                    ),
                    "amount": -amount,
                    "currency": None,
                },
            )
        )
    for inv, amount in paired.values():
        # the other half of the pair: the invoice this statement's money
        # paid, at what it paid, named for whose it is
        code = foreign(inv)
        payee = inv.customer
        invoiced += amount
        events.append(
            (
                inv.date,
                0,
                inv.id,
                {
                    "kind": "invoice",
                    "document_id": inv.id,
                    "date": inv.date,
                    "type": document_label(inv, words),
                    "number": inv.invoice_number,
                    "description": (
                        f"for {payee.name if payee is not None else 'another customer'}: "
                        f"#{inv.invoice_number}"
                    ),
                    "amount": amount,
                    "currency": code or None,
                },
            )
        )

    journaled = Decimal(0)
    for entry in source.journal(on_statement):
        journaled += entry.amount
        txn = entry.transaction
        name = subs.get(entry.party_id)
        events.append(
            (
                txn.date,
                4,
                txn.id,
                {
                    "kind": "journal",
                    "document_id": txn.id,
                    "date": txn.date,
                    "type": "Journal Entry",
                    "number": txn.reference or "",
                    # the entry's own words are the bookkeeper's, as an
                    # invoice's notes are; the customer reads what it does
                    "description": " · ".join(
                        ([name] if name else []) + ["adjustment to the account"]
                    ),
                    "memo": " · ".join(p for p in (name, txn.description) if p),
                    "amount": entry.amount,
                    "currency": None,
                },
            )
        )

    events.sort(key=lambda e: e[:3])
    running = Decimal(0)
    lines = []
    for *_, line in events:
        running += line["amount"]
        line["balance"] = running
        lines.append(line)
    return {
        "lines": lines,
        "total_invoiced": invoiced,
        "total_payments": received,
        "total_credits": credited,
        "total_refunds": refunded,
        "total_returned": sent_back,
        "total_journal": journaled,
        "balance_due": running,
        "retainage_held": retainage,
        "home_currency": home,
        "has_foreign": any(line["currency"] for line in lines),
    }


@router.get("/customer-statement/{customer_id}/pdf")
def customer_statement_pdf(
    customer_id: int = Path(ge=BIGINT_MIN, le=BIGINT_MAX),
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """Customer statement PDF."""
    if not as_of_date:
        as_of_date = date.today()

    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    company = get_settings(db)
    pdf_bytes = generate_statement_pdf(
        customer, statement_activity(db, customer, as_of_date), company, as_of_date
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(f"Statement_{customer.name}.pdf")
        },
    )


@router.post("/batch-email-statements")
def batch_email_statements(request: Request, db: Session = Depends(get_db)):
    """Email a statement to every customer with an overdue invoice.

    Reports what actually went out. send_email() returns False rather than
    raising when SMTP is not set up or the server refuses; this counted
    every attempt as sent, so with no mail server at all A/R Aging said
    "Sent 2 statements" (explore 2.17.3, W-H7). A draft was never sent to
    the customer, so it is not overdue and does not trigger a statement."""
    from app.services.email_service import send_email

    settings = get_settings(db)
    as_of_date = date.today()

    overdue_invoices = (
        db.query(Invoice)
        .filter(Invoice.status.in_([InvoiceStatus.SENT, InvoiceStatus.PARTIAL]))
        .filter(Invoice.balance_due > 0)
        .filter(Invoice.due_date < as_of_date)
        .all()
    )
    # A sub-customer billed with its parent (#638) is on the parent's
    # statement: the parent gets one statement carrying it, the sub none.
    from app.services.sub_customers import billed_to

    owners = billed_to(db, {inv.customer_id for inv in overdue_invoices})
    customer_ids = sorted(set(owners.values()))
    if not customer_ids:
        return {"sent": 0, "failed": 0, "errors": []}
    if not (settings.get("smtp_host") or "").strip():
        raise HTTPException(
            status_code=400,
            detail=(
                "Email isn't set up yet, so no statements were sent. Enter your "
                "mail server under Settings, Email, then try again."
            ),
        )

    sent = 0
    failed = 0
    errors = []
    notes = []
    # the display name (DBA, #679) when one is set: the statement goes to
    # the customer, who knows the company by it
    company_name = settings.get("display_name") or settings.get("company_name") or ""

    for cid in customer_ids:
        customer = db.query(Customer).filter(Customer.id == cid).first()
        # the customer's own email, or its first contact that receives
        # statements; the other such contacts are copied (#1231)
        to_email, copies = send_addresses(db, customer, "statement")
        if not customer or not to_email:
            errors.append(
                f"{customer.name if customer else cid}: no email address on file"
            )
            failed += 1
            continue

        ok = False
        ran = False
        refused = None
        try:
            pdf_bytes = generate_statement_pdf(
                customer,
                statement_activity(db, customer, as_of_date),
                settings,
                as_of_date,
            )

            ran = True
            ok = send_email(
                db=db,
                to_email=to_email,
                cc=copies or None,
                subject=f"Account Statement — {company_name or 'Our Company'}",
                html_body=(
                    f"<p>Dear {html.escape(customer.name)},</p>"
                    "<p>Please find your account statement attached.</p>"
                    f"<p>{html.escape(company_name)}</p>"
                ),
                attachment_bytes=pdf_bytes,
                attachment_name=f"Statement_{customer.name}.pdf",
                entity_type="statement",
                entity_id=cid,
            )
        except Exception as exc:
            logger.exception("Failed to send statement to customer %s", customer.id)
            if isinstance(exc, LocalTemplateError):
                refused = exc.user_text  # names the local template (#1235)
        if ok:
            sent += 1
            note = note_for_last_send(db, "statement", cid)
            if note:
                notes.append(f"{customer.name}: {note}")
        else:
            failed += 1
            if refused:
                errors.append(f"{customer.name}: {refused}")
                continue
            # the reply's sentence when the send ran and the server said
            # why (#811); the raw text stays in the email log
            errors.append(
                failed_send_line(
                    db,
                    "statement",
                    cid,
                    reads_mail_server_words(request),
                    f"{customer.name}: the statement",
                    ran,
                )
            )

    return with_notes({"sent": sent, "failed": failed, "errors": errors}, notes, db)


@router.post("/collection-letters")
def collection_letters(
    data: CollectionLetterRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Generate and optionally email collection letters. While they are
    paused under Automatic Emails (#1680) none are emailed."""
    from app.services.collections import LETTER_DAYS, letter_invoices
    from app.services.email_pause import (
        LETTERS,
        EmailPaused,
        is_paused,
        stopped_line,
    )
    from app.services.email_service import send_email

    letter_type = data.letter_type
    customer_ids = data.customer_ids
    send_email_flag = data.send_email
    settings = get_settings(db)
    today = date.today()

    if send_email_flag and is_paused(db, LETTERS):
        raise HTTPException(status_code=400, detail=EmailPaused(LETTERS).message)

    by_customer = letter_invoices(
        db, today, LETTER_DAYS.get(letter_type, 30), customer_ids
    )

    generated = 0
    emailed = 0
    errors = []
    notes = []

    for cid, invs in by_customer.items():
        customer = db.query(Customer).filter(Customer.id == cid).first()
        if not customer:
            continue
        if send_email_flag and is_paused(db, LETTERS):
            # paused while this run was sending
            errors.append(stopped_line(LETTERS))
            break

        # Add days_overdue to each invoice for the template
        for inv in invs:
            inv.days_overdue = (today - inv.due_date).days if inv.due_date else 0

        total_due = sum(float(inv.balance_due) for inv in invs)

        try:
            pdf_bytes = generate_collection_letter_pdf(
                customer, invs, settings, letter_type, total_due
            )
            generated += 1

            # a collection letter goes where reminders go: the customer's
            # own email, or its first contact that receives reminders, the
            # other such contacts copied (#1231)
            to_email, copies = send_addresses(db, customer, "collection")
            if send_email_flag and not to_email:
                errors.append(f"{customer.name}: no email address on file")
            elif send_email_flag:
                type_labels = {
                    "30": "Payment Reminder",
                    "60": "Second Notice",
                    "90": "Final Notice",
                }
                # send_email() returns False instead of raising; only a
                # letter that went out counts as emailed.
                if send_email(
                    db=db,
                    to_email=to_email,
                    cc=copies or None,
                    subject=f"{type_labels.get(letter_type, 'Collection Notice')} — {settings.get('display_name') or settings.get('company_name', '')}",
                    html_body=f"<p>Dear {html.escape(customer.name)},</p><p>Please see the attached collection notice regarding your outstanding balance of ${total_due:,.2f}.</p>",
                    attachment_bytes=pdf_bytes,
                    attachment_name=f"Collection_{letter_type}day_{customer.name}.pdf",
                    entity_type="collection",
                    entity_id=cid,
                ):
                    emailed += 1
                    note = note_for_last_send(db, "collection", cid)
                    if note:
                        notes.append(f"{customer.name}: {note}")
                else:
                    # the same words as the other batch sends (W-218)
                    errors.append(
                        failed_send_line(
                            db,
                            "collection",
                            cid,
                            reads_mail_server_words(request),
                            f"{customer.name}: the letter",
                        )
                    )
        except Exception:
            logger.exception(
                "Failed to generate collection letter for customer %s", customer.id
            )
            errors.append(f"{customer.name}: unable to generate collection letter")

    return with_notes(
        {"generated": generated, "emailed": emailed, "errors": errors}, notes, db
    )
