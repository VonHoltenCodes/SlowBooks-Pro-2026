# ============================================================================
# Unified Search — expands global search to all entity types
# Feature 4: server-side ILIKE across customers, vendors, items, classes,
# accounts, invoices, estimates, payments — 5 results per category
#
# A query that reads as an amount ("612.30", "$1,234.50", "612") also
# finds the documents for that amount, to the cent: invoices and bills by
# total or balance due, sales receipts, credit memos and estimates by
# total, payments by amount. Searching 612.30 found nothing (2.17.3
# exploratory test, W-L8).
#
# Transactions (#695): QuickBooks Desktop's Find reaches every posting by
# its memo, reference number or amount. A check by its number, a journal
# entry or register entry by its memo, an expense by its reference, a bill
# payment by its check number are found here, each opening its document as
# the report drill-downs do (a bank entry, its register).
#
# Names (#1276): a vendor's or customer's name (or company), inactive ones
# included, also finds their documents and postings: a vendor's bills,
# checks, bill payments and register entries, a customer's invoices, sales
# receipts, estimates, credit memos, payments, and any deposit or register
# entry with a line naming the customer. In every
# section the direct matches (number, reference, memo, amount) come first,
# newest first, and the name matches after them, so a name that holds the
# text typed ("84 Lumber" for 84, "Co" in every "Co.") never pushes a
# document matched by its own number or amount out of the section.
#
# Contacts (#1231): a contact's name, title, email, phone or mobile finds
# its customer or vendor, listed after the ones matched by their own name,
# and the result names the contact that matched. Phones match on their
# digits, and only for text written as a phone number (phone_digits).
#
# Employees (2.33.1): an active employee by name or by the company's own
# employee number, the number typed in full first. Only for a reader the
# employee directory is open to (an accountant's sign-in or token is not,
# app.main._role_allows); never by a Social Security number.
# ============================================================================

import re
from decimal import Decimal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import case, false, func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.accounts import Account
from app.models.bills import Bill, BillPayment, BillStatus
from app.models.classes import TxnClass
from app.models.contacts import Contact, Customer, Vendor
from app.models.credit_memos import CreditMemo
from app.models.items import Item
from app.models.invoices import INVOICE_NOT_POSTED, Invoice
from app.models.estimates import Estimate
from app.models.payments import Payment
from app.models.payroll import Employee
from app.models.users import ROLE_ACCOUNTANT
from app.routes._roles import current_role
from app.models.transactions import Transaction, TransactionLine
from app.services import imported_pay, labor_text
from app.services.bank_register import (
    payees_for,
    references_for,
    source_link,
    voided_transaction_ids,
)
from app.services.contacts import (
    contact_matching,
    matched_contact_names,
    phone_digits,
)

router = APIRouter(prefix="/api/search", tags=["search"])

LIMIT_PER = 5

_AMOUNT_RE = re.compile(r"\$?\s*(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?")
_HALF_CENT = Decimal("0.005")


def _amount(q: str):
    """The query as an amount to the cent, or None when it is not one."""
    text = q.strip()
    if not _AMOUNT_RE.fullmatch(text):
        return None
    return Decimal(text.replace("$", "").replace(",", "").strip()).quantize(
        Decimal("0.01")
    )


def _is_amount(column, amount):
    """column equals the amount to the cent. A half-cent window rather than
    ==, so a value SQLite keeps as a float still matches exactly the cents
    typed — and never a neighbouring cent."""
    if amount is None:
        return false()
    return column.between(amount - _HALF_CENT, amount + _HALF_CENT)


def _direct_first(direct):
    """Order key: a row matched by its own number, reference, memo or amount
    (0) before one found only by its vendor's or customer's name (1)."""
    return case((direct, 0), else_=1)


def _named_vendors(pattern):
    """The vendors whose name or company holds the text,
    inactive ones too (their history is still theirs), so a vendor's name
    finds its bills, checks and bill payments, as QuickBooks' Find does."""
    return select(Vendor.id).where(
        Vendor.name.ilike(pattern) | Vendor.company.ilike(pattern)
    )


def _named_customers(pattern):
    """The customers whose name or company holds the text, for the same."""
    return select(Customer.id).where(
        Customer.name.ilike(pattern) | Customer.company.ilike(pattern)
    )


def _by_contact(owner_column, pattern, digits):
    """The customers (or vendors) with an active contact whose name, title
    or email holds the text, or whose phone or mobile holds the digits of a
    number typed as a phone number (#1231), as a subquery the way the name
    matches are."""
    return select(owner_column).where(
        owner_column.isnot(None),
        Contact.is_active,
        contact_matching(pattern, digits),
    )


@router.get("")
def unified_search(
    request: Request, q: str = Query(min_length=2), db: Session = Depends(get_db)
):
    pattern = f"%{q}%"
    amount = _amount(q)
    results = {}
    vendors_named = _named_vendors(pattern)
    customers_named = _named_customers(pattern)
    digits = phone_digits(q)

    # Customers, and (#1231) a customer found by one of its active
    # contacts: the contact's name, title, email, phone or mobile. A
    # customer matched by its own name, company or email comes first; one
    # found only by a contact says which contact (``contact``). Inactive
    # customers stay out, as before, and so do inactive contacts.
    direct = (
        Customer.name.ilike(pattern)
        | Customer.company.ilike(pattern)
        | Customer.email.ilike(pattern)
    )
    customers = (
        db.query(Customer, case((direct, True), else_=False))
        .filter(
            Customer.is_active,
            direct | Customer.id.in_(_by_contact(Contact.customer_id, pattern, digits)),
        )
        .order_by(_direct_first(direct), Customer.id)
        .limit(LIMIT_PER)
        .all()
    )
    if customers:
        named = matched_contact_names(
            db,
            Contact.customer_id,
            [c.id for c, own in customers if not own],
            pattern,
            digits,
        )
        results["customers"] = [
            {
                "id": c.id,
                "name": c.name,
                "company": c.company,
                "email": c.email,
                "contact": None if own else named.get(c.id),
            }
            for c, own in customers
        ]

    # Vendors, and a vendor found by one of its active contacts, the same way
    direct = Vendor.name.ilike(pattern) | Vendor.company.ilike(pattern)
    vendors = (
        db.query(Vendor, case((direct, True), else_=False))
        .filter(
            Vendor.is_active,
            direct | Vendor.id.in_(_by_contact(Contact.vendor_id, pattern, digits)),
        )
        .order_by(_direct_first(direct), Vendor.id)
        .limit(LIMIT_PER)
        .all()
    )
    if vendors:
        named = matched_contact_names(
            db,
            Contact.vendor_id,
            [v.id for v, own in vendors if not own],
            pattern,
            digits,
        )
        results["vendors"] = [
            {
                "id": v.id,
                "name": v.name,
                "company": v.company,
                "contact": None if own else named.get(v.id),
            }
            for v, own in vendors
        ]

    # Employees, by name or employee number
    if current_role(request) != ROLE_ACCOUNTANT:
        exact = func.lower(Employee.employee_number) == q.strip().lower()
        emps = (
            db.query(Employee)
            .filter(
                Employee.is_active,
                Employee.first_name.ilike(pattern)
                | Employee.last_name.ilike(pattern)
                | (Employee.first_name + " " + Employee.last_name).ilike(pattern)
                | Employee.employee_number.ilike(pattern),
            )
            .order_by(_direct_first(exact), Employee.last_name, Employee.first_name)
            .limit(LIMIT_PER)
            .all()
        )
        if emps:
            results["employees"] = [
                {
                    "id": e.id,
                    "name": f"{e.first_name} {e.last_name}",
                    "employee_number": e.employee_number,
                }
                for e in emps
            ]

    # Items
    items = (
        db.query(Item)
        .filter(
            Item.is_active,
            (Item.name.ilike(pattern) | Item.description.ilike(pattern)),
        )
        .limit(LIMIT_PER)
        .all()
    )
    if items:
        results["items"] = [
            {"id": i.id, "name": i.name, "item_type": i.item_type.value} for i in items
        ]

    # Classes (#234): a hit opens the class's own page. Archived ones are
    # found too — they still open, with their history.
    classes = (
        db.query(TxnClass)
        .filter(TxnClass.name.ilike(pattern))
        .order_by(TxnClass.is_archived, TxnClass.name)
        .limit(LIMIT_PER)
        .all()
    )
    if classes:
        results["classes"] = [
            {"id": c.id, "name": c.name, "is_archived": bool(c.is_archived)}
            for c in classes
        ]

    # Accounts (#240): by number or name; a hit opens the account's register
    # (the bank register for a bank or card account, the drill-down for the
    # rest). Inactive accounts are found too: their history still opens.
    accounts = (
        db.query(Account)
        .filter(Account.account_number.ilike(pattern) | Account.name.ilike(pattern))
        .order_by(Account.is_active.desc(), Account.account_number)
        .limit(LIMIT_PER)
        .all()
    )
    if accounts:
        results["accounts"] = [
            {
                "id": a.id,
                "account_number": a.account_number,
                "name": a.name,
                "account_type": a.account_type.value,
                "bank_kind": a.bank_kind,
                "is_active": bool(a.is_active),
            }
            for a in accounts
        ]

    # Invoices (a sales receipt is listed under its own heading below)
    direct = (
        Invoice.invoice_number.ilike(pattern)
        | _is_amount(Invoice.total, amount)
        | (
            (Invoice.status.notin_(INVOICE_NOT_POSTED))
            & _is_amount(Invoice.balance_due, amount)
        )
    )
    invoices = (
        db.query(Invoice)
        .filter(
            Invoice.is_sales_receipt.is_(False),
            direct | Invoice.customer_id.in_(customers_named),
        )
        .order_by(_direct_first(direct), Invoice.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if invoices:
        results["invoices"] = [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "customer_name": inv.customer.name if inv.customer else "",
                "total": float(inv.total),
                "balance_due": float(inv.balance_due or 0),
                "status": inv.status.value,
            }
            for inv in invoices
        ]

    # Sales receipts
    direct = Invoice.invoice_number.ilike(pattern) | _is_amount(Invoice.total, amount)
    receipts = (
        db.query(Invoice)
        .filter(
            Invoice.is_sales_receipt.is_(True),
            direct | Invoice.customer_id.in_(customers_named),
        )
        .order_by(_direct_first(direct), Invoice.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if receipts:
        results["sales_receipts"] = [
            {
                "id": r.id,
                "invoice_number": r.invoice_number,
                "customer_name": r.customer.name if r.customer else "",
                "total": float(r.total),
                "status": r.status.value,
            }
            for r in receipts
        ]

    # Bills
    direct = (
        Bill.bill_number.ilike(pattern)
        | _is_amount(Bill.total, amount)
        | ((Bill.status != BillStatus.VOID) & _is_amount(Bill.balance_due, amount))
    )
    bills = (
        db.query(Bill)
        .filter(direct | Bill.vendor_id.in_(vendors_named))
        .order_by(_direct_first(direct), Bill.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if bills:
        results["bills"] = [
            {
                "id": b.id,
                "bill_number": b.bill_number,
                "vendor_name": b.vendor.name if b.vendor else "",
                "total": float(b.total),
                "status": b.status.value,
            }
            for b in bills
        ]

    # Credit memos
    direct = CreditMemo.memo_number.ilike(pattern) | _is_amount(
        CreditMemo.total, amount
    )
    memos = (
        db.query(CreditMemo)
        .filter(direct | CreditMemo.customer_id.in_(customers_named))
        .order_by(_direct_first(direct), CreditMemo.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if memos:
        results["credit_memos"] = [
            {
                "id": m.id,
                "memo_number": m.memo_number,
                "customer_name": m.customer.name if m.customer else "",
                "total": float(m.total),
                "status": m.status.value,
            }
            for m in memos
        ]

    # Estimates
    direct = Estimate.estimate_number.ilike(pattern) | _is_amount(
        Estimate.total, amount
    )
    estimates = (
        db.query(Estimate)
        .filter(direct | Estimate.customer_id.in_(customers_named))
        .order_by(_direct_first(direct), Estimate.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if estimates:
        results["estimates"] = [
            {
                "id": e.id,
                "estimate_number": e.estimate_number,
                "customer_name": e.customer.name if e.customer else "",
                "total": float(e.total),
                "status": e.status.value,
            }
            for e in estimates
        ]

    # Payments (by reference or check number, or amount; then by the
    # customer's name)
    direct = (
        Payment.reference.ilike(pattern)
        | Payment.check_number.ilike(pattern)
        | _is_amount(Payment.amount, amount)
    )
    payments = (
        db.query(Payment)
        .filter(direct | Payment.customer_id.in_(customers_named))
        .order_by(_direct_first(direct), Payment.date.desc())
        .limit(LIMIT_PER)
        .all()
    )
    if payments:
        results["payments"] = [
            {
                "id": p.id,
                "amount": float(p.amount),
                "date": p.date.isoformat(),
                "customer_name": p.customer.name if p.customer else "",
                "method": p.method,
            }
            for p in payments
        ]

    txns = _transactions(db, pattern, amount, vendors_named, customers_named)
    if txns:
        results["transactions"] = txns

    return results


# Postings a section above already lists by number and amount: an invoice
# (a sales receipt's too), a bill, a credit memo, a customer payment.
_OWN_SECTION = ("invoice", "bill", "credit_memo", "payment")
# A void's reversal, an edit's or an applied payment's adjustment: not a
# transaction of its own (the voided one is listed, and says so).
_SIDE_POSTINGS = ("_void", "_edit", "_apply")


def _transactions(
    db: Session, pattern: str, amount, vendors_named=None, customers_named=None
):
    """Posted transactions whose memo, description, reference or check
    number holds the text, or whose total is the amount to the cent; newest
    first. Voided ones are found too, marked. Also those paid
    to a vendor (a check, a bill payment, a register entry linked to it) or
    naming a customer on a line, whose name holds the text, listed after
    the direct matches."""
    if vendors_named is None:
        vendors_named = _named_vendors(pattern)
    if customers_named is None:
        customers_named = _named_customers(pattern)
    total = (
        select(func.coalesce(func.sum(TransactionLine.debit), 0))
        .where(TransactionLine.transaction_id == Transaction.id)
        .scalar_subquery()
    )
    # A reader without payroll access is not given a job's labor by the
    # name on it (2.34.1): the labor lines' text is left out of what the
    # search reads, so the entry is found by its number and amount only.
    its_words = [TransactionLine.description.ilike(pattern)]
    if labor_text.withheld_from(db):
        its_words += [
            ~TransactionLine.description.like(f"%{mark}%")
            for mark in labor_text.LABOR_MARKS
        ]
    line_memo = (
        select(TransactionLine.id)
        .where(TransactionLine.transaction_id == Transaction.id, *its_words)
        .exists()
    )
    bp_check = select(BillPayment.id).where(BillPayment.check_number.ilike(pattern))
    bp_vendor = select(BillPayment.id).where(BillPayment.vendor_id.in_(vendors_named))
    line_customer = (
        select(TransactionLine.id)
        .where(
            TransactionLine.transaction_id == Transaction.id,
            TransactionLine.customer_id.in_(customers_named),
        )
        .exists()
    )
    kind = func.coalesce(Transaction.source_type, "")
    its_header = Transaction.description.ilike(pattern)
    if labor_text.withheld_from(db):
        # ... nor a time-off entry by the employee named in its header
        for mark in labor_text.LABOR_MARKS:
            its_header = its_header & ~func.coalesce(Transaction.description, "").like(
                f"%{mark}%"
            )
    its_text = its_header | Transaction.memo.ilike(pattern) | line_memo
    if labor_text.withheld_from(db):
        # ... nor an imported paycheck by the employee it names (#1934):
        # found by its number and amount only
        not_pay = ~imported_pay.is_pay_clause(Transaction)
        its_text = its_text & not_pay
    direct = (
        its_text
        | Transaction.reference.ilike(pattern)
        | ((kind == "bill_payment") & Transaction.source_id.in_(bp_check))
        | _is_amount(total, amount)
    )
    named = (
        # an expense's source_id is its vendor (expenses.py)
        ((kind == "expense") & Transaction.source_id.in_(vendors_named))
        | ((kind == "bill_payment") & Transaction.source_id.in_(bp_vendor))
        | Transaction.vendor_id.in_(vendors_named)
        | line_customer
    )
    if labor_text.withheld_from(db):
        named = named & not_pay
    query = db.query(Transaction, total).filter(
        kind.notin_(_OWN_SECTION),
        *[~kind.endswith(end, autoescape=True) for end in _SIDE_POSTINGS],
        direct | named,
    )
    rows = (
        query.order_by(
            _direct_first(direct), Transaction.date.desc(), Transaction.id.desc()
        )
        .limit(LIMIT_PER)
        .all()
    )
    if not rows:
        return []
    txns = [t for t, _ in rows]
    ids = [t.id for t in txns]
    voided = voided_transaction_ids(db, ids)
    payees = payees_for(db, txns)
    refs = references_for(db, txns)
    # a bank entry opens its register: the bank or card account it is on
    registers = dict(
        db.query(TransactionLine.transaction_id, TransactionLine.account_id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            TransactionLine.transaction_id.in_(
                [t.id for t in txns if t.source_type == "bank_entry"] or [0]
            ),
            Account.bank_kind.isnot(None),
        )
        .all()
    )
    # The words found (2.31.6, W-112): a bank entry keeps its memo
    # on its lines and its payee (or "Bank entry") on the description, the
    # memo column empty, so one found by its memo was listed with none. With
    # no memo of its own the result says the description or the line's memo,
    # whichever holds the text searched, so it shows the words it matched.
    line_words = {}
    for txn_id, words in (
        db.query(TransactionLine.transaction_id, TransactionLine.description)
        .filter(TransactionLine.transaction_id.in_(ids), *its_words)
        .order_by(TransactionLine.id)
        .all()
    ):
        line_words.setdefault(txn_id, words)
    text = pattern.strip("%").lower()

    def _memo(t):
        if t.memo:
            return t.memo
        for words in (t.description, line_words.get(t.id)):
            if words and text in words.lower():
                return words
        return t.description or line_words.get(t.id) or ""

    return [
        {
            "id": t.id,
            "date": t.date.isoformat(),
            "source_type": t.source_type or "journal",
            "source_kind": t.source_kind,
            "reference": refs.get(t.id, ""),
            "description": imported_pay.for_reader(db, t, t.description or ""),
            "memo": imported_pay.for_reader(db, t, _memo(t)),
            "payee": payees.get(t.id, ""),
            "total": float(tot or 0),
            "voided": t.id in voided,
            "link": source_link(t) or f"/#/journal/{t.id}",
            "register_account_id": registers.get(t.id),
        }
        for t, tot in rows
    ]
