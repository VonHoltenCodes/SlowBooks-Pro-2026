# ============================================================================
# CSV Export Service — export entities to CSV format
# Feature 14: Uses Python stdlib csv module
# ============================================================================

import csv
from decimal import ROUND_HALF_UP, Decimal
import io
import re

from sqlalchemy.orm import Session

from app.models.contacts import Customer, Vendor
from app.models.items import Item
from app.models.invoices import Invoice
from app.models.accounts import Account

_FORMULA_LEADS = ("=", "+", "-", "@", "\t", "\r")
# A whole cell that is just a signed decimal is a number, not a formula:
# -1234.56, -0.5, and the money_text form -$1,234.56 the reconciliation CSV
# carries (thousands in strict groups of three). ASCII digits only. The
# integer part is a single 0 or has no leading zero, so a reference like
# -0001 is not taken for the number -1 (reviewer, #410).
_PLAIN_NUMBER = re.compile(
    r"[-+]?\$?(?:[0-9]{1,3}(?:,[0-9]{3})+|0|[1-9][0-9]*)(?:\.[0-9]+)?"
)


class _Identifier(str):
    """A cell an exporter marks as an identifier — a phone or fax number, a
    reference, an audit before/after snapshot — rather than an amount. A
    formula lead is still neutralised, but a value that merely looks like a
    number ("+15551234567", "-0001") keeps its apostrophe so a spreadsheet
    shows it verbatim instead of 4.47911E+11 or -1 (reviewer, #410)."""

    __slots__ = ()


def _is_plain_number(value: str) -> bool:
    """True when the whole cell is just a signed amount that should sum in a
    spreadsheet (-1234.56, -$1,234.56). A leading + with no decimal point is
    a phone or a code, not money, so it is not a plain number; a leading zero
    is already excluded by the pattern (reviewer, #410)."""
    if not _PLAIN_NUMBER.fullmatch(value):
        return False
    return not (value[0] == "+" and "." not in value)


def _rate_text(value) -> str:
    """A unit price as a person writes it: at least two places, and the
    third and fourth only when they carry a digit — 12.50, 0.045 — now that
    line rates are stored to four places (a $12.50 rate read "12.5000")."""
    if value is None:
        return ""
    d = Decimal(str(value))
    text = format(d.quantize(Decimal("0.0001")), "f")
    whole, _, frac = text.partition(".")
    frac = frac.rstrip("0")
    return f"{whole}.{frac.ljust(2, '0')}"


def _money_cell(value) -> Decimal:
    """A money cell to the cent: "-20.00" and "1234.50", where float() wrote
    "-20.0" and "1234.5" (macbase1, 2.18.0 gate). A Decimal, not a string,
    so _SafeWriter never takes a negative amount for a formula."""
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class _Verbatim(str):
    """A cell holding the product's own fixed wording — P&L Detail's
    "-SPLIT-", QuickBooks' word for a transaction across several accounts —
    not anything a person typed. It is text in a spreadsheet as it stands
    (no formula), so it is written without the guard's apostrophe, which
    Excel shows. User data is never marked this way."""

    __slots__ = ()


def _csv_safe(value: str) -> str:
    """Neutralize spreadsheet formula injection. A cell beginning with
    =, +, -, @, TAB, or CR is treated as a formula by Excel/Sheets; prefixing
    with an apostrophe forces plain text without changing the displayed value.
    A customer named `=HYPERLINK(...)` otherwise executes on open.
    A plain signed number ("-1234.56") is left alone so a loss still sums
    (SlowBooks-Pro-Testing#101); "-1+1" or "-SUM(A1)" is still prefixed. An
    _Identifier cell (a phone number, a reference) is always kept as text so
    "+15551234567" does not open as 1.5551e10 (reviewer, #410)."""
    if isinstance(value, _Verbatim):
        return str(value)
    if value and value[0] in _FORMULA_LEADS:
        if isinstance(value, _Identifier) or not _is_plain_number(value):
            return "'" + value
    return value


def strip_formula_guard(value):
    """The importers' half of _csv_safe: take off the apostrophe the export
    put in front of a formula-shaped value, so re-importing our own file
    gives back `=HYPERLINK(...)` rather than a second customer named
    `'=HYPERLINK(...)` (2.17.3 exploratory test, W-M15). Only an apostrophe
    followed by one of the guarded characters is removed; any other value,
    and anything that is not text, passes through untouched."""
    if (
        isinstance(value, str)
        and len(value) > 1
        and value[0] == "'"
        and value[1] in _FORMULA_LEADS
    ):
        return value[1:]
    return value


class _SafeWriter:
    """csv.writer wrapper that runs every STRING cell through _csv_safe.
    Numbers / None / dates pass through untouched so output formatting and
    types are preserved (only text cells can carry an injection payload)."""

    def __init__(self, fileobj):
        self._w = csv.writer(fileobj)

    def writerow(self, row):
        self._w.writerow([_csv_safe(c) if isinstance(c, str) else c for c in row])


def export_customers(db: Session) -> str:
    from app.services.contact_balances import customer_balances

    customers = db.query(Customer).filter(Customer.is_active).all()
    # Customer.balance is never written; the balance is summed from the
    # open documents (services/contact_balances).
    balances = customer_balances(db, [c.id for c in customers])
    # Name is the customer's full name, "Parent: Sub" for a sub-customer
    # (#638; 2.31.1 gate, W-61): two properties' Unit 1 rows are told
    # apart. The parents are read in one query for their names.
    parent_ids = {c.parent_customer_id for c in customers if c.parent_customer_id}
    if parent_ids:
        db.query(Customer).filter(Customer.id.in_(parent_ids)).all()
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        [
            "ID",
            "Name",
            "Company",
            "Email",
            "Phone",
            "Address",
            "City",
            "State",
            "ZIP",
            "Terms",
            "Balance",
        ]
    )
    for c in customers:
        writer.writerow(
            [
                c.id,
                c.full_name,
                c.company or "",
                c.email or "",
                _Identifier(c.phone or ""),
                c.bill_address1 or "",
                c.bill_city or "",
                c.bill_state or "",
                c.bill_zip or "",
                c.terms or "",
                _money_cell(balances.get(c.id, 0)),
            ]
        )
    return output.getvalue()


def export_vendors(db: Session) -> str:
    from app.services.contact_balances import vendor_balances

    vendors = db.query(Vendor).filter(Vendor.is_active).all()
    balances = vendor_balances(db, [v.id for v in vendors])
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        [
            "ID",
            "Name",
            "Company",
            "Email",
            "Phone",
            "Address",
            "City",
            "State",
            "ZIP",
            "Terms",
            "Balance",
        ]
    )
    for v in vendors:
        writer.writerow(
            [
                v.id,
                v.name,
                v.company or "",
                v.email or "",
                _Identifier(v.phone or ""),
                v.address1 or "",
                v.city or "",
                v.state or "",
                v.zip or "",
                v.terms or "",
                _money_cell(balances.get(v.id, 0)),
            ]
        )
    return output.getvalue()


def export_items(db: Session) -> str:
    from app.services import item_custom_fields

    items = db.query(Item).filter(Item.is_active).all()
    output = io.StringIO()
    writer = _SafeWriter(output)
    # The custom fields the company uses (#2015), one column each, headed
    # Custom 1 to Custom 5 whatever the company calls them, so the import
    # reads the file back after a field is renamed. A company that names no
    # field gets the file it always got.
    custom = list(item_custom_fields.names_from_db(db))
    # Code after Name (#445), as the item form shows it; Negative Price is
    # the item's "Discount or concession" flag (#639)
    writer.writerow(
        [
            "ID",
            "Name",
            "Code",
            "Type",
            "Description",
            "Rate",
            "Cost",
            "Taxable",
            "Negative Price",
            *(item_custom_fields.csv_heading(key) for key in custom),
        ]
    )
    for i in items:
        writer.writerow(
            [
                i.id,
                i.name,
                i.code or "",
                i.item_type.value,
                i.description or "",
                _rate_text(i.rate or 0),
                _rate_text(i.cost or 0),
                i.is_taxable,
                bool(i.allows_negative_price),
                *(getattr(i, key) or "" for key in custom),
            ]
        )
    return output.getvalue()


def export_invoices(db: Session, date_from=None, date_to=None) -> str:
    q = db.query(Invoice)
    if date_from:
        q = q.filter(Invoice.date >= date_from)
    if date_to:
        q = q.filter(Invoice.date <= date_to)
    invoices = q.order_by(Invoice.date).all()

    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        [
            "Invoice #",
            "Customer",
            "Date",
            "Due Date",
            "Status",
            "Subtotal",
            "Tax",
            "Total",
            "Paid",
            "Balance",
        ]
    )
    for inv in invoices:
        writer.writerow(
            [
                inv.invoice_number,
                inv.customer.name if inv.customer else "",
                inv.date.isoformat(),
                inv.due_date.isoformat() if inv.due_date else "",
                inv.status.value,
                _money_cell(inv.subtotal),
                _money_cell(inv.tax_amount),
                _money_cell(inv.total),
                _money_cell(inv.amount_paid),
                _money_cell(inv.balance_due),
            ]
        )
    return output.getvalue()


def export_employees(db: Session) -> str:
    """The Employees list (2.33.1): every employee, active or not, by last
    name, with the company's employee number. The directory's fields only:
    no pay rate, tax election, address or any part of a Social Security
    number."""
    from app.models.payroll import Employee

    def word(v) -> str:
        v = getattr(v, "value", v)
        return str(v or "").replace("_", " ")

    rows = db.query(Employee).order_by(Employee.last_name, Employee.first_name).all()
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        [
            "ID",
            "Employee number",
            "First name",
            "Last name",
            "Email",
            "Hire date",
            "Pay type",
            "Pay frequency",
            "Work state",
            "Status",
        ]
    )
    for e in rows:
        writer.writerow(
            [
                e.id,
                _Identifier(e.employee_number or ""),
                e.first_name,
                e.last_name,
                e.email or "",
                e.hire_date.isoformat() if e.hire_date else "",
                word(e.pay_type),
                word(e.pay_frequency),
                e.work_state or "",
                "Active" if e.is_active else "Inactive",
            ]
        )
    return output.getvalue()


def export_accounts(db: Session) -> str:
    accounts = db.query(Account).order_by(Account.account_number).all()
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        ["Number", "Name", "Type", "Detail type", "Balance", "Active", "System"]
    )
    for a in accounts:
        writer.writerow(
            [
                a.account_number or "",
                a.name,
                a.account_type.value,
                a.detail_type_label,
                _money_cell(a.balance),
                a.is_active,
                a.is_system,
            ]
        )
    return output.getvalue()


def _cls_name(db, class_id) -> str:
    if not class_id:
        return ""
    from app.models.classes import TxnClass

    row = db.get(TxnClass, class_id)
    return row.name if row else ""


def _job_name(db, job_id) -> str:
    if not job_id:
        return ""
    from app.models.jobs import Job

    row = db.get(Job, job_id)
    return row.full_name if row else ""


def export_classes(db: Session) -> str:
    from app.models.classes import TxnClass

    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(["ID", "Name", "Archived"])
    for c in (
        db.query(TxnClass)
        .filter(TxnClass.is_system_default.is_(False))
        .order_by(TxnClass.name)
        .all()
    ):
        writer.writerow([c.id, c.name, "Y" if c.is_archived else "N"])
    return output.getvalue()


def _headers(db: Session, names: list[str]) -> list[str]:
    """A file's column names in the company's words ("Grant", "Donor" and
    "Fund" on a nonprofit). Only for files nothing imports back: an export
    the CSV import reads keeps the column names the importer reads."""
    from app.services.terminology import terms_from_db

    t = terms_from_db(db)
    return [t.text(name) for name in names]


def export_jobs(db: Session) -> str:
    from app.models.jobs import Job

    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        _headers(
            db,
            [
                "ID",
                "Customer",
                "Job",
                "Customer:Job",
                "Job #",
                "Status",
                "Type",
                "Start",
                "Projected End",
                "Contract Amount",
                "Active",
            ],
        )
    )
    for j in db.query(Job).order_by(Job.customer_id, Job.name).all():
        cust = j.customer.name if j.customer else ""
        writer.writerow(
            [
                j.id,
                cust,
                j.name,
                f"{cust}:{j.name}",
                j.job_number or "",
                j.status,
                j.job_type or "",
                j.start_date or "",
                j.projected_end_date or "",
                j.contract_amount or "",
                "Y" if j.is_active else "N",
            ]
        )
    return output.getvalue()


def export_bills(db: Session, date_from=None, date_to=None) -> str:
    from app.models.bills import Bill, BillStatus

    q = db.query(Bill).filter(Bill.status != BillStatus.VOID)
    if date_from:
        q = q.filter(Bill.date >= date_from)
    if date_to:
        q = q.filter(Bill.date <= date_to)
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        _headers(
            db,
            [
                "Bill #",
                "Vendor",
                "Date",
                "Due",
                "Terms",
                "Status",
                "Class",
                "Job",
                "Line",
                "Account",
                "Cost Code",
                "Description",
                "Qty",
                "Rate",
                "Amount",
                "Subtotal",
                "Tax",
                "Total",
                "Balance Due",
            ],
        )
    )
    for b in q.order_by(Bill.date, Bill.id).all():
        vendor = b.vendor.name if b.vendor else ""
        cls = _cls_name(db, b.class_id)
        job = _job_name(db, b.job_id)
        for i, ln in enumerate(b.lines, 1):
            writer.writerow(
                [
                    b.bill_number,
                    vendor,
                    b.date,
                    b.due_date or "",
                    b.terms or "",
                    b.status.value,
                    cls,
                    (_job_name(db, ln.job_id) or job),
                    i,
                    ln.account.name if ln.account else "",
                    ln.cost_code.label if getattr(ln, "cost_code", None) else "",
                    ln.description or "",
                    ln.quantity,
                    _rate_text(ln.rate),
                    ln.amount,
                    b.subtotal,
                    b.tax_amount,
                    b.total,
                    b.balance_due,
                ]
            )
    return output.getvalue()


def export_deposits(db: Session, date_from=None, date_to=None) -> str:
    from app.models.transactions import Transaction
    from app.services.undeposited_funds import dead_transaction_ids, deposit_bank_line

    q = db.query(Transaction).filter(Transaction.source_type == "deposit")
    if date_from:
        q = q.filter(Transaction.date >= date_from)
    if date_to:
        q = q.filter(Transaction.date <= date_to)
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        [
            "Deposit ID",
            "Date",
            "Reference",
            "Memo",
            "Bank Account",
            "Line",
            "From Account",
            "Description",
            "Amount",
        ]
    )
    deposits = q.order_by(Transaction.date, Transaction.id).all()
    # a voided deposit carries no flag, only a second entry reversing it: it
    # is no line of the file (#1711), as on the Deposits page
    voided = dead_transaction_ids(db, deposits)
    for t in deposits:
        if t.id in voided:
            continue
        # a fee taken off the deposit (#1689) is a line of less than zero,
        # so the lines add up to what reached the bank
        bank = deposit_bank_line(t)
        bank_name = bank.account.name if bank and bank.account else ""
        for i, ln in enumerate(
            [ln for ln in t.lines if ln is not bank and (ln.credit or ln.debit)], 1
        ):
            writer.writerow(
                [
                    t.id,
                    t.date,
                    t.reference or "",
                    t.description or "",
                    bank_name,
                    i,
                    ln.account.name if ln.account else "",
                    ln.description or "",
                    ln.credit if ln.credit else -ln.debit,
                ]
            )
    return output.getvalue()


def export_sales_receipts(db: Session, date_from=None, date_to=None) -> str:
    from app.models.invoices import INVOICE_NOT_POSTED, Invoice

    q = db.query(Invoice).filter(
        Invoice.is_sales_receipt.is_(True), Invoice.status.notin_(INVOICE_NOT_POSTED)
    )
    if date_from:
        q = q.filter(Invoice.date >= date_from)
    if date_to:
        q = q.filter(Invoice.date <= date_to)
    output = io.StringIO()
    writer = _SafeWriter(output)
    writer.writerow(
        _headers(
            db,
            [
                "Receipt #",
                "Customer",
                "Date",
                "Class",
                "Job",
                "Line",
                "Item",
                "Description",
                "Qty",
                "Rate",
                "Taxable",
                "Amount",
                "Subtotal",
                "Tax",
                "Total",
            ],
        )
    )
    for inv in q.order_by(Invoice.date, Invoice.id).all():
        cust = inv.customer.name if inv.customer else ""
        cls = _cls_name(db, inv.class_id)
        job = _job_name(db, inv.job_id)
        for i, ln in enumerate(inv.lines, 1):
            writer.writerow(
                [
                    inv.invoice_number,
                    cust,
                    inv.date,
                    cls,
                    job,
                    i,
                    ln.item.name if ln.item else "",
                    ln.description or "",
                    ln.quantity,
                    _rate_text(ln.rate),
                    "Y" if ln.is_taxable else "N",
                    ln.amount,
                    inv.subtotal,
                    inv.tax_amount,
                    inv.total,
                ]
            )
    return output.getvalue()


def export_vendor_payments(
    db: Session, vendor_id: int, date_from=None, date_to=None
) -> str:
    """A vendor's payment history (#335, #569): bill payments, direct
    expenses and bank-feed entries in date order with a running total,
    voided rows marked and left out of the totals, a total line last.
    No dates is all time; the vendor page sends year to date."""
    from app.services.vendor_payments import vendor_payment_history

    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    history = vendor_payment_history(db, vendor_id, date_from, date_to)
    output = io.StringIO()
    writer = _SafeWriter(output)  # formula guard; amounts stay numbers
    writer.writerow(["Vendor", vendor.name if vendor else ""])
    writer.writerow(["Period", f"{date_from or 'start'} to {date_to or 'today'}"])
    writer.writerow([])
    writer.writerow(VENDOR_PAYMENT_COLUMNS)
    for r in history["rows"]:
        writer.writerow(
            [
                r["date"],
                VENDOR_PAYMENT_KINDS[r["kind"]],
                r["method"],
                _Identifier(r["reference"]),
                _money_cell(r["amount"]),
                _money_cell(r["running_total"]),
                r["paid_from"],
                r["memo"],
                "yes" if r["is_voided"] else "",
            ]
        )
    writer.writerow(
        ["", "", "", "Total paid", _money_cell(history["total"]), "", "", "", ""]
    )
    return output.getvalue()


VENDOR_PAYMENT_COLUMNS = [
    "Date",
    "Type",
    "Method",
    "Check # / Ref",
    "Amount",
    "Running total",
    "Paid from",
    "Notes",
    "Voided",
]
VENDOR_PAYMENT_KINDS = {
    "bill_payment": "Bill payment",
    "expense": "Expense",
    "bank_entry": "Bank entry",
}
