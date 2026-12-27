# ============================================================================
# Reports on a cash basis (#483, docs/design/cash-basis.md).
#
# Every ledger line carries a basis. An invoice's or bill's lines count on
# the accrual basis only; a payment writes, into its own entry, the cash
# recognition of what it collected or paid — the document's income or
# expense lines prorated by the amount applied — and those count on the
# cash basis only. The reading a query gets is chosen on the session
# (app/models/transactions.py); this module says which lines are which,
# builds the cash lines, and backfills a file that predates the column.
# ============================================================================

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.bills import Bill, BillPayment, BillPaymentAllocation, BillStatus
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment, PaymentAllocation
from app.models.transactions import (
    BASIS_ACCRUAL,
    BASIS_BOTH,
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ACCRUAL,
    READ_ALL,
    READ_CASH,
    Transaction,
    TransactionLine,
)

log = logging.getLogger(__name__)

# Payments written between commits by the backfill.
BACKFILL_BATCH = 200

# Entries whose every line counts on the accrual basis only: the documents
# that put something on A/R or A/P, their voids and the adjustments an edit
# posts beside them. Everything else is "both" unless a line says otherwise.
ACCRUAL_SOURCE_TYPES = frozenset(
    {
        "invoice",
        "invoice_void",
        "invoice_edit",
        "late_fee",
        "bill",
        "bill_void",
        "bill_edit",
        "credit_memo",
        "credit_memo_void",
        "vendor_credit",
        "vendor_credit_void",
    }
)

# The entries a customer payment's cash lines are prorated over: the
# invoice's own posting, the cost-of-goods entry the stock movement posts
# under the same source, a late fee added to it, and an edit's adjustment.
INVOICE_SOURCE_TYPES = ("invoice", "invoice_edit", "late_fee")
BILL_SOURCE_TYPES = ("bill", "bill_edit")

# The columns that tie a cash recognition line to the invoice or bill it
# recognizes, so an edit of that document can rewrite them.
INVOICE_LINK = "recognizes_invoice_id"
BILL_LINK = "recognizes_bill_id"
LINK_KEYS = (INVOICE_LINK, BILL_LINK)

# The company default, and what the report parameter may say.
REPORT_BASES = (READ_ACCRUAL, READ_CASH)
SETTING_KEY = "report_basis"

# QuickBooks' accounts for money received or paid against no document yet,
# created on demand like 3900 and 6999 are.
UNAPPLIED_INCOME = ("4950", "Unapplied Cash Payment Income", AccountType.INCOME)
UNAPPLIED_EXPENSE = (
    "6990",
    "Unapplied Cash Bill Payment Expense",
    AccountType.EXPENSE,
)


def basis_words(basis: str | None) -> str:
    """What a report's PDF period or CSV preamble adds to name the basis it
    ran on: " (cash basis)" or " (accrual basis)" (#1630; only the cash
    basis was named before), and nothing for a report that has no basis.
    The screen says the same words (reports.js `_basisName`)."""
    return f" ({basis} basis)" if basis in REPORT_BASES else ""


def default_basis_for(source_type: str | None) -> str:
    """The basis a line takes when it names none: accrual for the documents
    in ACCRUAL_SOURCE_TYPES, both for everything else."""
    return BASIS_ACCRUAL if source_type in ACCRUAL_SOURCE_TYPES else BASIS_BOTH


def company_basis(db: Session) -> str:
    """The company's default report basis (Settings → Company)."""
    from app.services.settings_service import get_setting_raw

    value = (get_setting_raw(db, SETTING_KEY) or "").strip().lower()
    return value if value in REPORT_BASES else READ_ACCRUAL


def resolve_basis(db: Session, requested: str | None) -> str:
    """The basis a report runs on: the `basis` parameter when given, else
    the company default. Anything else is a 422 saying what is accepted."""
    if requested is None or requested == "":
        return company_basis(db)
    if not isinstance(requested, str) or requested.lower() not in REPORT_BASES:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422, detail="basis must be accrual, cash or left out"
        )
    return requested.lower()


def reading(basis: str) -> dict:
    """Execution options that read the ledger on `basis`, for
    `.execution_options(**reading(basis))`."""
    return {LEDGER_BASIS_OPTION: basis}


def receivable_note(db: Session, as_of, basis: str) -> str | None:
    """A short note for a cash-basis report when A/R or A/P is not zero at
    `as_of`, else None. History that came in as journal entries (a QuickBooks
    Desktop ledger import, opening A/R and A/P) counts on both bases and is
    not converted, so a balance left there must not be read as cash."""
    if basis != READ_CASH:
        return None
    from sqlalchemy import func

    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.control_accounts import MissingControlAccount

    ids = []
    for resolve in (get_ar_account_id, get_ap_account_id):
        try:
            ids.append(resolve(db))
        except MissingControlAccount:
            pass
    if not ids:
        return None
    rows = (
        db.query(
            TransactionLine.account_id,
            func.coalesce(func.sum(TransactionLine.debit - TransactionLine.credit), 0),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id.in_(ids), Transaction.date <= as_of)
        .group_by(TransactionLine.account_id)
        .execution_options(**reading(READ_CASH))
        .all()
    )
    if not any(_q(net) != 0 for _, net in rows):
        return None
    return (
        "Accounts Receivable or Accounts Payable is not zero on this cash-basis "
        "report. That balance came in as journal entries (an imported ledger or "
        "opening balances), which are not converted to cash, so do not read that "
        "history as cash."
    )


# ---------------------------------------------------------------------------
# What the cash basis recognized of the sales, for the sales reports (#1062)
# ---------------------------------------------------------------------------


def _standing_settlements():
    """A select of every standing settlement entry of a customer's
    invoices: a payment not voided, and an early-payment discount's credit
    memo not voided. A voided payment's cash lines stay in its entry beside
    their reversal (which names no invoice), so only these entries count. The
    bank's return of a payment (#1841) counts beside it, on its own date: its
    lines name the invoices whose sale they take back."""
    from sqlalchemy import union

    from app.models.credit_memos import CreditMemo, CreditMemoStatus
    from app.services import customer_refunds, returned_checks

    return union(
        select(Transaction.id).where(
            *customer_refunds.standing(
                returned_checks.PAYMENT_RETURN, returned_checks.PAYMENT_RETURN_VOID
            )
        ),
        select(Payment.transaction_id).where(
            Payment.is_voided.isnot(True), Payment.transaction_id.isnot(None)
        ),
        select(CreditMemo.transaction_id).where(
            CreditMemo.discount_payment_id.isnot(None),
            CreditMemo.status != CreditMemoStatus.VOID,
            CreditMemo.transaction_id.isnot(None),
        ),
    )


def recognized_sales(db: Session, start_date, end_date) -> dict[int, dict]:
    """What the cash basis recognized of each invoice from `start_date` to
    `end_date`: {invoice_id: {"income": Decimal, "tax": Decimal}}, signed
    credit-positive. Read from the cash lines the invoice's payments (and
    early-payment discounts) wrote, dated by their entry: the lines the
    cash-basis Profit and Loss reads, so a sales report built on them
    counts a sale when it is paid and in the proportion paid, and ties to
    that P&L. `income` is the lines on income accounts, `tax` the lines on
    Sales Tax Payable, `other` the lines on the accounts an item that posts
    to no income account sells through (a security deposit's liability,
    W-205): billed and paid, but not income."""
    return _sales_in_cash_lines(
        db,
        TransactionLine.recognizes_invoice_id,
        start_date,
        end_date,
        TransactionLine.recognizes_invoice_id.isnot(None),
        TransactionLine.transaction_id.in_(_standing_settlements()),
    )


def refunded_sales(db: Session, start_date, end_date) -> dict[int, dict]:
    """What the cash basis took back of each credit memo from `start_date`
    to `end_date`, by its refunds (#1840), as recognized_sales gives an
    invoice's: {credit_memo_id: {"income", "tax", "other"}}, each negative.
    A credit memo nobody was paid for counts for nothing."""
    from app.services import customer_refunds as cr

    return _sales_in_cash_lines(
        db,
        Transaction.source_id,
        start_date,
        end_date,
        *cr.standing(cr.CREDIT_MEMO_REFUND, "credit_memo_refund_void"),
    )


def _sales_in_cash_lines(db: Session, key_column, start_date, end_date, *which):
    """The cash lines `which` picks, dated in the period, summed by
    `key_column` into income, tax and other (see recognized_sales)."""
    from app.models.accounts import Account
    from app.services.control_accounts import MissingControlAccount
    from app.services.sales_income import non_income_accounts

    try:
        from app.services.accounting import get_sales_tax_account_id

        tax_id = get_sales_tax_account_id(db)
    except MissingControlAccount:
        tax_id = None
    other_ids = non_income_accounts(db) - {tax_id}
    rows = (
        db.query(
            key_column,
            TransactionLine.account_id,
            Account.account_type,
            TransactionLine.debit,
            TransactionLine.credit,
        )
        .select_from(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(
            TransactionLine.basis == BASIS_CASH,
            Transaction.date >= start_date,
            Transaction.date <= end_date,
            *which,
        )
        .execution_options(**reading(READ_ALL))
    )
    out: dict[int, dict] = {}
    for document_id, account_id, account_type, debit, credit in rows:
        amount = Decimal(str(credit or 0)) - Decimal(str(debit or 0))
        if account_type == AccountType.INCOME:
            key = "income"
        elif tax_id is not None and account_id == tax_id:
            key = "tax"
        elif account_id in other_ids:
            key = "other"
        else:
            continue
        entry = out.setdefault(
            document_id,
            {"income": Decimal("0"), "tax": Decimal("0"), "other": Decimal("0")},
        )
        entry[key] += amount
    return out


def unapplied_cash_income(db: Session, start_date, end_date) -> dict[int, Decimal]:
    """{customer_id: amount}: the Unapplied Cash Payment Income the cash
    basis counts from `start_date` to `end_date`, by the customer whose
    payment it is: money received and not yet applied to an invoice, less
    what was applied later or refunded (the cash P&L's 4950 line)."""
    out: dict[int, Decimal] = {}
    for payment, amount in unapplied_cash_payments(db, start_date, end_date):
        out[payment.customer_id] = out.get(payment.customer_id, Decimal("0")) + amount
    return {k: v for k, v in out.items() if v != 0}


def unapplied_cash_payments(db: Session, start_date, end_date) -> list[tuple]:
    """[(payment, amount)]: unapplied_cash_income by payment, in date
    order, each payment's 4950 cash lines netted (a payment applied in full
    since nets to nothing and is left out) with those of the refunds of it
    (#1840) and of the bank's return of it (#1841), which count on their own
    dates."""
    from sqlalchemy import and_, or_

    from app.models.accounts import Account
    from app.services import customer_refunds, returned_checks

    number, _name, _type = UNAPPLIED_INCOME
    entry_of = or_(
        Payment.transaction_id == Transaction.id,
        and_(
            Payment.id == Transaction.source_id,
            *customer_refunds.standing(
                customer_refunds.PAYMENT_REFUND, "payment_refund_void"
            ),
        ),
        and_(
            Payment.id == Transaction.source_id,
            *customer_refunds.standing(
                returned_checks.PAYMENT_RETURN, returned_checks.PAYMENT_RETURN_VOID
            ),
        ),
    )
    rows = (
        db.query(Payment, TransactionLine.debit, TransactionLine.credit)
        .select_from(Payment)
        .join(Transaction, entry_of)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(
            TransactionLine.basis == BASIS_CASH,
            TransactionLine.recognizes_invoice_id.is_(None),
            Account.account_number == number,
            Account.account_type == AccountType.INCOME,
            Payment.is_voided.isnot(True),
            Transaction.date >= start_date,
            Transaction.date <= end_date,
        )
        .order_by(Transaction.date, Payment.id)
        .execution_options(**reading(READ_ALL))
    )
    out: dict[int, list] = {}
    for payment, debit, credit in rows:
        amount = Decimal(str(credit or 0)) - Decimal(str(debit or 0))
        entry = out.setdefault(payment.id, [payment, Decimal("0")])
        entry[1] += amount
    return [(p, amount) for p, amount in out.values() if amount != 0]


def unapplied_income_id(db: Session) -> int:
    """4950, made on first need and remembered by id (#1432)."""
    from app.services import system_accounts

    return system_accounts.ensure(db, system_accounts.UNAPPLIED_INCOME_ROLE).id


def unapplied_expense_id(db: Session) -> int:
    """6990, made on first need and remembered by id (#1432)."""
    from app.services import system_accounts

    return system_accounts.ensure(db, system_accounts.UNAPPLIED_EXPENSE_ROLE).id


# ---------------------------------------------------------------------------
# Recognition lines of a document
# ---------------------------------------------------------------------------


def _q(value) -> Decimal:
    from app.services.accounting import _q as quantize

    return quantize(value)


def document_lines(
    db: Session,
    source_types,
    source_id: int,
    control_account_id: int,
    skip_account_ids=(),
) -> list[dict]:
    """The lines a document recognizes, netted by account and dimensions:
    every line of its entries except the control account's (A/R or A/P),
    each as {account_id, amount, class_id, job_id, cost_code_id, cost_type,
    function}, `amount` signed credit-positive. `skip_account_ids` leaves
    out more accounts (the retainage account). Read on every basis: the
    entries are accrual ones, and a repair may run before they are tagged."""
    rows = (
        db.query(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            Transaction.source_type.in_(tuple(source_types)),
            Transaction.source_id == source_id,
            TransactionLine.account_id.notin_((control_account_id, *skip_account_ids)),
        )
        .order_by(TransactionLine.id)
        .execution_options(**reading(READ_ALL))
        .all()
    )
    netted: dict[tuple, dict] = {}
    for ln in rows:
        key = (
            ln.account_id,
            ln.class_id,
            ln.job_id,
            ln.cost_code_id,
            ln.cost_type,
            ln.function,
        )
        entry = netted.setdefault(
            key,
            {
                "account_id": ln.account_id,
                "class_id": ln.class_id,
                "job_id": ln.job_id,
                "cost_code_id": ln.cost_code_id,
                "cost_type": ln.cost_type,
                "function": ln.function,
                "amount": Decimal("0"),
            },
        )
        entry["amount"] += Decimal(str(ln.credit or 0)) - Decimal(str(ln.debit or 0))
    return [e for e in netted.values() if e["amount"] != 0]


def prorate(lines: list[dict], applied: Decimal, total: Decimal) -> list[dict]:
    """Each line's share of `applied` out of `total`, to the cent, the
    rounding cent on the largest share, so the shares add up to `applied`
    exactly. Lines keep their sign (a discount stays a debit)."""
    applied = _q(applied)
    if total == 0 or applied == 0 or not lines:
        return []
    ratio = applied / total
    shares = []
    for line in lines:
        share = _q(line["amount"] * ratio)
        if share != 0:
            shares.append({**line, "amount": share})
    if not shares:
        return []
    off = applied - sum((s["amount"] for s in shares), Decimal("0"))
    if off != 0:
        biggest = max(shares, key=lambda s: abs(s["amount"]))
        biggest["amount"] += off
    return [s for s in shares if s["amount"] != 0]


# The columns a recognition line is netted by.
DIMENSIONS = (
    "account_id",
    "class_id",
    "job_id",
    "cost_code_id",
    "cost_type",
    "function",
)


def _dims(line: dict) -> tuple:
    return tuple(line.get(k) for k in DIMENSIONS)


def running_share(full, prior, applied, total) -> Decimal:
    """One settlement's share of `full` (a figure of a document: its tax,
    its sales) when `prior` of `total` was settled before it and it settles
    `applied` more: the rounded running total less what the earlier
    settlements took (#804). The shares of a document settled in full add
    up to `full` exactly, and a part settled never takes more than its
    rounded share of the running total."""
    total = Decimal(str(total))
    if total == 0:
        return Decimal("0")
    full = Decimal(str(full))
    prior = Decimal(str(prior))
    done = prior + Decimal(str(applied))
    return _q(full * done / total) - _q(full * prior / total)


def settle(
    lines: list[dict], total: Decimal, prior: list[dict], applied: Decimal
) -> list[dict]:
    """One settlement's share of a document's recognition lines (#804): the
    lines prorated to the running total (what earlier settlements
    recognized, `prior`, plus `applied`) less what those earlier
    settlements recognized, line by line. The shares add up to `applied`
    exactly, and once the running total reaches the document's total every
    line has been recognized to the cent: the settlement that settles the
    document carries the rounding left by the others."""
    done = sum((p["amount"] for p in prior), Decimal("0"))
    netted: dict[tuple, dict] = {}
    for line in prorate(lines, done + _q(applied), total):
        netted[_dims(line)] = dict(line)
    for p in prior:
        key = _dims(p)
        if key in netted:
            netted[key]["amount"] -= p["amount"]
        else:
            netted[key] = {**p, "amount": -p["amount"]}
    return [s for s in netted.values() if s["amount"] != 0]


def _settlement_entries(db: Session, document, invoice: bool):
    """A select of the entry ids that settle part of a document and stand:
    its payments' that are neither void nor returned by the bank (#1841), and
    its standing early-payment discounts'."""
    from sqlalchemy import union

    from app.models.credit_memos import CreditMemo, CreditMemoStatus
    from app.models.vendor_credits import VendorCredit, VendorCreditStatus
    from app.services.returned_checks import returned_ids

    if invoice:
        paid = (
            select(Payment.transaction_id)
            .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
            .where(
                PaymentAllocation.invoice_id == document.id,
                Payment.is_voided.isnot(True),
                Payment.id.notin_(returned_ids()),
                Payment.transaction_id.isnot(None),
            )
        )
        discounted = select(CreditMemo.transaction_id).where(
            CreditMemo.original_invoice_id == document.id,
            CreditMemo.discount_payment_id.isnot(None),
            CreditMemo.status != CreditMemoStatus.VOID,
            CreditMemo.transaction_id.isnot(None),
        )
    else:
        paid = (
            select(BillPayment.transaction_id)
            .join(
                BillPaymentAllocation,
                BillPaymentAllocation.bill_payment_id == BillPayment.id,
            )
            .where(
                BillPaymentAllocation.bill_id == document.id,
                BillPayment.is_voided.isnot(True),
                BillPayment.transaction_id.isnot(None),
            )
        )
        discounted = select(VendorCredit.transaction_id).where(
            VendorCredit.original_bill_id == document.id,
            VendorCredit.discount_bill_payment_id.isnot(None),
            VendorCredit.status != VendorCreditStatus.VOID,
            VendorCredit.transaction_id.isnot(None),
        )
    return union(paid, discounted)


def _recognized_before(
    db: Session, document, *, invoice: bool, control_id: int, entry=None
) -> list[dict]:
    """What the standing settlements of a document have recognized of it so
    far, netted by account and dimensions, `amount` credit-positive. With
    `entry` (a rewrite), only the settlements entered before it, by date
    then entry, count; without (a posting now), all of them do. A voided
    payment's lines stay in its entry beside their reversal, so the entries
    are the standing settlements', not every line that names the document."""
    from sqlalchemy import and_, or_

    # the session does not autoflush: a discount entered a moment ago in
    # this request (its entry id set on its credit) is an earlier settlement
    db.flush()
    link = (
        TransactionLine.recognizes_invoice_id
        if invoice
        else TransactionLine.recognizes_bill_id
    )
    q = (
        db.query(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            link == document.id,
            TransactionLine.basis == BASIS_CASH,
            TransactionLine.account_id != control_id,
            TransactionLine.transaction_id.in_(
                _settlement_entries(db, document, invoice)
            ),
        )
    )
    if entry is not None:
        q = q.filter(
            or_(
                Transaction.date < entry.date,
                and_(Transaction.date == entry.date, Transaction.id < entry.id),
            )
        )
    netted: dict[tuple, dict] = {}
    for ln in q.order_by(TransactionLine.id).execution_options(**reading(READ_ALL)):
        line = {k: getattr(ln, k) for k in DIMENSIONS}
        amount = Decimal(str(ln.credit or 0)) - Decimal(str(ln.debit or 0))
        key = _dims(line)
        if key in netted:
            netted[key]["amount"] += amount
        else:
            netted[key] = {**line, "amount": amount}
    return [e for e in netted.values() if e["amount"] != 0]


def _cash_line(line: dict, memo: str) -> dict:
    """A recognition line as create_journal_entry takes it: a positive
    amount is a credit, a negative one a debit."""
    amount = line["amount"]
    return {
        "account_id": line["account_id"],
        "debit": -amount if amount < 0 else Decimal("0"),
        "credit": amount if amount > 0 else Decimal("0"),
        "description": memo,
        "class_id": line.get("class_id"),
        "job_id": line.get("job_id"),
        "cost_code_id": line.get("cost_code_id"),
        "cost_type": line.get("cost_type"),
        "function": line.get("function"),
        "basis": BASIS_CASH,
        # the document this line recognizes (#483), when it names one
        **{k: line[k] for k in LINK_KEYS if line.get(k) is not None},
    }


def _ledger_posted(db: Session, document) -> bool:
    """Whether the QuickBooks Online ledger import posted this invoice and
    that posting stands. Its lines are `both`: its income and A/R already
    count on the cash view, so a payment on it recognizes nothing more."""
    from app.services.qbo_documents import import_posting, invoice_origin

    return import_posting(db, invoice_origin(db, document)) is not None


def _recognition(
    db: Session,
    document,
    *,
    invoice: bool,
    control_id: int,
    applied_home: Decimal,
    memo: str,
    entry=None,
) -> list[dict]:
    """The cash lines recognizing `applied_home` of one invoice or bill: its
    recognition pool (`recognition_pool`) settled by the running-total rule
    (`settle`, #804) after what its earlier settlements recognized, each
    line on the same side as on the document and tied to it. `entry` is
    the settlement's own entry when its lines are rewritten (only the
    settlements before it count as earlier); a posting now leaves it out
    and comes after all of them. A document with nothing to recognize (an
    import that posted no lines) is recognized to the unapplied account
    instead. `applied_home` is signed credit-positive: an invoice's is
    positive, a bill's negative."""
    lines, total = recognition_pool(
        db, document, invoice=invoice, control_id=control_id
    )
    shares = []
    if total and lines:
        prior = _recognized_before(
            db, document, invoice=invoice, control_id=control_id, entry=entry
        )
        shares = settle(lines, total, prior, applied_home)
    if not shares:
        if applied_home == 0:
            return []
        fallback = unapplied_income_id if invoice else unapplied_expense_id
        shares = [{"account_id": fallback(db), "amount": applied_home}]
    link_key = INVOICE_LINK if invoice else BILL_LINK
    return [_cash_line({**s, link_key: document.id}, memo) for s in shares]


def _by_document(applied: list[tuple]) -> list[tuple]:
    """(document, applied_home) pairs with one pair per document, in the
    order first seen: a document's share is settled once per entry, after
    what was settled before it."""
    out: dict[int, list] = {}
    for document, amount in applied:
        if document.id in out:
            out[document.id][1] += _q(amount)
        else:
            out[document.id] = [document, _q(amount)]
    return [tuple(pair) for pair in out.values()]


def customer_payment_cash_lines(
    db: Session, ar_id: int, applied: list[tuple], unapplied_home, memo: str
) -> list[dict]:
    """The cash lines of a customer payment's entry (#483): for each
    (invoice, applied_home) the invoice's income, discount, sales tax and
    cost lines prorated; the unapplied remainder to Unapplied Cash Payment
    Income; and one Dr A/R for the whole, so the cash lines balance."""
    out: list[dict] = []
    for invoice, applied_home in _by_document(applied):
        if _ledger_posted(db, invoice):
            continue
        out.extend(
            _recognition(
                db,
                invoice,
                invoice=True,
                control_id=ar_id,
                applied_home=_q(applied_home),
                memo=memo,
            )
        )
    unapplied_home = _q(unapplied_home or 0)
    if unapplied_home > 0:
        out.append(
            _cash_line(
                {"account_id": unapplied_income_id(db), "amount": unapplied_home}, memo
            )
        )
    return _balanced_on(out, ar_id, memo)


def bill_payment_cash_lines(
    db: Session, ap_id: int, applied: list[tuple], unapplied_home, memo: str
) -> list[dict]:
    """The mirror for a bill payment: each bill's expense, cost and inventory
    lines prorated (debits), the remainder to Unapplied Cash Bill Payment
    Expense, and one Cr A/P for the whole. A retainage-release bill
    recognizes the held expense of the bills it releases."""
    out: list[dict] = []
    for bill, applied_home in _by_document(applied):
        # a bill's lines are debits: recognize -applied of credit
        out.extend(
            _recognition(
                db,
                bill,
                invoice=False,
                control_id=ap_id,
                applied_home=-_q(applied_home),
                memo=memo,
            )
        )
    unapplied_home = _q(unapplied_home or 0)
    if unapplied_home > 0:
        out.append(
            _cash_line(
                {"account_id": unapplied_expense_id(db), "amount": -unapplied_home},
                memo,
            )
        )
    return _balanced_on(out, ap_id, memo)


# ---------------------------------------------------------------------------
# Retainage: held back on a payment, recognized when the release is paid
# ---------------------------------------------------------------------------


def _retainage_ids(db: Session, invoice: bool = False) -> tuple:
    """The retainage account, when the chart has it: Retainage Receivable
    (1150) for an invoice, Retainage Payable (2050) for a bill. A document
    holding retainage posts part of itself there, and that part is not
    income or expense on the cash basis until the release is paid."""
    from app.services import control_accounts

    found = control_accounts.find(db, "1150" if invoice else "2050")
    return (found,) if found is not None else ()


def _retainage_of(document) -> tuple[Decimal, Decimal]:
    """(held, released) by one document, both >= 0, in its own currency.
    A pay application whose retainage percent was dropped holds a negative
    amount: that is a release of what earlier applications held."""
    held = _q(document.retainage_held or 0)
    released = _q(document.retainage_released or 0)
    if held < 0:
        held, released = Decimal("0"), released - held
    return held, released


def _carry_and_whole(db: Session, lines: list[dict], invoice: bool):
    """Split a document's lines into those that carry its retainage and those
    recognized whole. An owner's retainage is held on the work, before tax,
    so an invoice's sales tax (its liability lines) is collected whole with
    the net; on a bill every line carries it (its tax is part of the cost)."""
    if not invoice or not lines:
        return lines, []
    from app.models.accounts import Account

    ids = {ln["account_id"] for ln in lines}
    liability = {
        a.id
        for a in db.query(Account.id).filter(
            Account.id.in_(ids), Account.account_type == AccountType.LIABILITY
        )
    }
    carry = [ln for ln in lines if ln["account_id"] not in liability]
    whole = [ln for ln in lines if ln["account_id"] in liability]
    return carry, whole


def _merge(lines: list[dict]) -> list[dict]:
    """Lines netted by account and dimensions, as document_lines nets them."""
    netted: dict[tuple, dict] = {}
    for ln in lines:
        key = tuple(
            ln.get(k)
            for k in (
                "account_id",
                "class_id",
                "job_id",
                "cost_code_id",
                "cost_type",
                "function",
            )
        )
        if key in netted:
            netted[key]["amount"] += ln["amount"]
        else:
            netted[key] = dict(ln)
    return [e for e in netted.values() if e["amount"] != 0]


def _retainage_group(db: Session, document, invoice: bool) -> list:
    """The documents a release draws on, with it, oldest first: on the owner
    side the job's invoices, on the sub side the commitment's bills; void
    ones left out."""
    if invoice:
        if document.job_id is None:
            return []
        return (
            db.query(Invoice)
            .filter(
                Invoice.job_id == document.job_id,
                Invoice.status != InvoiceStatus.VOID,
            )
            .order_by(Invoice.id)
            .all()
        )
    if document.po_id is None:
        return []
    return (
        db.query(Bill)
        .filter(
            Bill.po_id == document.po_id,
            Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),
        )
        .order_by(Bill.id)
        .all()
    )


def _release_shares(group: list, document) -> list[tuple]:
    """[(holding document, share)] that `document`'s release draws on. Each
    release in the group, oldest first, takes from the documents held before
    it in proportion to what each still holds, so a set of releases that
    gives back all that was held recognizes each document's held part once.
    Worked from the documents alone, so a payment posted today and the
    backfill of an older book write the same lines."""
    left: dict[int, Decimal] = {}
    by_id = {d.id: d for d in group}
    for doc in group:
        held, released = _retainage_of(doc)
        if released > 0:
            outstanding = sum(left.values(), Decimal("0"))
            take = min(released, outstanding)
            pots = [{"id": i, "amount": v} for i, v in left.items() if v > 0]
            shares = prorate(pots, take, outstanding) if outstanding > 0 else []
            for s in shares:
                left[s["id"]] -= s["amount"]
            if doc.id == document.id:
                return [(by_id[s["id"]], s["amount"]) for s in shares]
        if held > 0:
            left[doc.id] = left.get(doc.id, Decimal("0")) + held
        if doc.id == document.id:
            return []
    return []


def _released_lines(db: Session, document, invoice: bool) -> list[dict]:
    """The lines `document`'s release recognizes: for each document it
    releases, that document's retainage-carrying lines prorated to the
    share (signed as on that document)."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.currency import to_home

    source_types = INVOICE_SOURCE_TYPES if invoice else BILL_SOURCE_TYPES
    control_id = get_ar_account_id(db) if invoice else get_ap_account_id(db)
    held_ids = _retainage_ids(db, invoice)
    sign = 1 if invoice else -1
    out: list[dict] = []
    group = _retainage_group(db, document, invoice)
    for holder, share in _release_shares(group, document):
        lines = document_lines(db, source_types, holder.id, control_id, held_ids)
        carry, _whole = _carry_and_whole(db, lines, invoice)
        base = sum((ln["amount"] for ln in carry), Decimal("0"))
        if base == 0:
            continue
        rate = holder.exchange_rate or Decimal("1")
        out.extend(prorate(carry, sign * to_home(share, rate), base))
    return out


def recognition_pool(
    db: Session, document, *, invoice: bool, control_id: int
) -> tuple[list[dict], Decimal]:
    """(lines, total): what the payments on one invoice or bill recognize,
    each payment prorating the lines by applied / total. `amount` is signed
    credit-positive. A document with no retainage gives its own lines, less
    the control account. One holding retainage leaves the retainage account
    out (it reads zero on the cash Balance Sheet): a bill's net paid is
    spread over all its lines; an invoice's over its income lines less the
    held part, with its sales tax whole, since retainage is held on the work
    before tax. A release (a release bill, a release pay application) adds
    the held part of the documents it releases, so that income or expense
    is recognized on the day the release is paid, on their accounts, jobs
    and cost codes, not as unapplied cash."""
    from app.services.currency import to_home

    source_types = INVOICE_SOURCE_TYPES if invoice else BILL_SOURCE_TYPES
    held_ids = _retainage_ids(db, invoice)
    lines = document_lines(db, source_types, document.id, control_id, held_ids)
    total = sum((ln["amount"] for ln in lines), Decimal("0"))
    held, released = _retainage_of(document)
    if held == 0 and released == 0:
        return lines, total
    if not invoice and released == 0:
        # a bill's payments spread the net over all its lines (net / total)
        return lines, total

    rate = document.exchange_rate or Decimal("1")
    sign = 1 if invoice else -1
    carry, whole = _carry_and_whole(db, lines, invoice)
    base = sum((ln["amount"] for ln in carry), Decimal("0"))
    pool = list(whole)
    if base != 0:
        # the part of this document's own lines not held back
        hold = sign * to_home(held, rate)
        if abs(hold) > abs(base):
            hold = base
        pool.extend(prorate(carry, base - hold, base) if base != hold else [])
    if released > 0:
        pool.extend(_released_lines(db, document, invoice))
    pool = _merge(pool)
    return pool, sum((ln["amount"] for ln in pool), Decimal("0"))


def discount_cash_lines(
    db: Session,
    control_id: int,
    document,
    amount_home,
    discount_account_id: int,
    memo: str,
    invoice: bool = True,
    entry=None,
) -> list[dict]:
    """The cash lines of an early-payment discount's entry (#664). The
    discount settles part of the document with no cash, so on the cash basis
    it recognizes that part as a payment would (an invoice's income and tax
    lines prorated, a bill's expense lines) against the discount account.
    A settled document then reads the same on both bases: its income less
    the discount, and all of its tax. An invoice the QuickBooks ledger import
    posted already counts its income on cash, so only the discount moves."""
    amount_home = _q(amount_home)
    if amount_home == 0:
        return []
    if invoice and _ledger_posted(db, document):
        return [
            _cash_line(
                {"account_id": discount_account_id, "amount": -amount_home}, memo
            ),
            {
                "account_id": control_id,
                "debit": Decimal("0"),
                "credit": amount_home,
                "description": memo,
                "basis": BASIS_CASH,
            },
        ]
    lines = _recognition(
        db,
        document,
        invoice=invoice,
        control_id=control_id,
        applied_home=amount_home if invoice else -amount_home,
        memo=memo,
        entry=entry,
    )
    net = sum((ln["credit"] - ln["debit"] for ln in lines), Decimal("0"))
    if net == 0:
        return lines
    return lines + [
        _cash_line({"account_id": discount_account_id, "amount": -net}, memo)
    ]


def _balanced_on(lines: list[dict], control_id: int, memo: str) -> list[dict]:
    """Add the control-account cash line that balances the recognition
    lines: Dr A/R when they are net credits (income), Cr A/P when net
    debits (expense)."""
    if not lines:
        return []
    net = sum((ln["credit"] - ln["debit"] for ln in lines), Decimal("0"))
    if net == 0:
        return lines
    return lines + [
        {
            "account_id": control_id,
            "debit": net if net > 0 else Decimal("0"),
            "credit": -net if net < 0 else Decimal("0"),
            "description": memo,
            "basis": BASIS_CASH,
        }
    ]


def apply_reclass_lines(
    db: Session, ar_id: int, invoice, applied_home, memo: str
) -> list[dict]:
    """When an unapplied remainder is applied to an invoice later: the
    invoice's recognition lines, and Unapplied Cash Payment Income debited
    for the same. Cash lines only; the accrual reading sees nothing.
    An invoice the QuickBooks ledger import posted already counts its income
    on cash (`both`), so the unapplied income is simply taken back to A/R."""
    if _ledger_posted(db, invoice):
        applied_home = _q(applied_home)
        if applied_home == 0:
            return []
        return [
            _cash_line(
                {"account_id": unapplied_income_id(db), "amount": -applied_home}, memo
            ),
            {
                "account_id": ar_id,
                "debit": Decimal("0"),
                "credit": applied_home,
                "description": memo,
                "basis": BASIS_CASH,
            },
        ]
    lines = _recognition(
        db,
        invoice,
        invoice=True,
        control_id=ar_id,
        applied_home=_q(applied_home),
        memo=memo,
    )
    if not lines:
        return []
    net = sum((ln["credit"] - ln["debit"] for ln in lines), Decimal("0"))
    if net == 0:
        return lines
    return lines + [
        _cash_line({"account_id": unapplied_income_id(db), "amount": -net}, memo)
    ]


# ---------------------------------------------------------------------------
# Editing a paid document: its payments' cash lines are recomputed
# ---------------------------------------------------------------------------


def _cash_lines_of(db: Session, transaction_id: int) -> list[TransactionLine]:
    return (
        db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == transaction_id,
            TransactionLine.basis == BASIS_CASH,
        )
        .order_by(TransactionLine.id)
        .execution_options(**reading(READ_ALL))
        .all()
    )


def _lines_to_rewrite(
    mine: list, theirs: list, only_document: bool, control_id: int
) -> list | None:
    """The cash lines of one payment's entry that recognize the document.
    Lines written since the link existed name it. A line written before it
    names nothing; those are the document's only when the payment paid this
    document alone with nothing left over, and then every cash line but the
    control account's is. Anything else is ambiguous and is left alone,
    reported as None."""
    if mine:
        return mine
    unlinked = [
        ln
        for ln in theirs
        if ln.recognizes_invoice_id is None and ln.recognizes_bill_id is None
    ]
    if not unlinked:
        return []
    if only_document:
        return [ln for ln in unlinked if ln.account_id != control_id]
    return None


def _standing_discounts(db: Session, document, invoice: bool) -> list:
    """The early-payment discounts standing on a document (credit memos on
    an invoice, vendor credits on a bill), with their entries."""
    from app.models.credit_memos import CreditMemo, CreditMemoStatus
    from app.models.vendor_credits import VendorCredit, VendorCreditStatus

    if invoice:
        standing = (
            db.query(CreditMemo)
            .filter(
                CreditMemo.original_invoice_id == document.id,
                CreditMemo.discount_payment_id.isnot(None),
                CreditMemo.status != CreditMemoStatus.VOID,
            )
            .all()
        )
    else:
        standing = (
            db.query(VendorCredit)
            .filter(
                VendorCredit.original_bill_id == document.id,
                VendorCredit.discount_bill_payment_id.isnot(None),
                VendorCredit.status != VendorCreditStatus.VOID,
            )
            .all()
        )
    out = []
    for credit in standing:
        txn = (
            db.get(Transaction, credit.transaction_id)
            if credit.transaction_id
            else None
        )
        if txn is not None:
            out.append((credit, txn))
    return out


def _rewrite_discount(
    db: Session, document, credit, txn, *, invoice: bool, control_id: int
) -> bool:
    """Rewrite one early-payment discount's cash lines from the document as
    it now stands, after the settlements entered before it (#665, #804)."""
    from app.services.audit import audited_bulk_delete

    # the discount account: the accrual line that is not the control's
    account_id = next(
        (
            ln.account_id
            for ln in db.query(TransactionLine)
            .filter(
                TransactionLine.transaction_id == txn.id,
                TransactionLine.basis == BASIS_ACCRUAL,
                TransactionLine.account_id != control_id,
            )
            .execution_options(**reading(READ_ALL))
        ),
        None,
    )
    if account_id is None:
        return False
    old = _cash_lines_of(db, txn.id)
    if old:
        audited_bulk_delete(
            db,
            db.query(TransactionLine)
            .filter(TransactionLine.id.in_([ln.id for ln in old]))
            .execution_options(**reading(READ_ALL)),
        )
    _insert_cash_lines(
        db,
        txn,
        discount_cash_lines(
            db,
            control_id,
            document,
            Decimal(str(credit.total)),
            account_id,
            txn.description or "Early-payment discount",
            invoice=invoice,
            entry=txn,
        ),
    )
    db.flush()
    return True


def _recompute(
    db: Session,
    document,
    *,
    invoice: bool,
    control_id: int,
    allocations,
    fully_applied,
    adopted: bool,
    rewritten_ids: set | None = None,
) -> int:
    """Rewrite, in each non-void payment and each standing early-payment
    discount of `document`, the cash lines that recognize it from the
    document's lines as they now stand, for the same applied amount and on
    the settlement's own date. They are rewritten in the order they were
    entered (date, then entry), each settled by the running-total rule
    after those before it (#804), so the last one carries the rounding and
    the document reads the same on both bases once it is settled. A
    settlement on or before the closing date keeps what it has; so does a
    payment whose older cash lines cannot be told from another document's.
    Returns the payments and discounts rewritten, and adds the payments'
    ids to `rewritten_ids` when it is given."""
    from app.services.audit import audited_bulk_delete
    from app.services.closing_date import get_closing_date
    from app.services.currency import to_home

    db.flush()  # lines added a moment ago (an adoption) are looked for below
    closing = get_closing_date(db)
    rate = document.exchange_rate or Decimal("1")
    link_key = INVOICE_LINK if invoice else BILL_LINK

    # every settlement once, in the order it was entered
    by_payment: dict[int, list] = {}
    for payment, alloc in allocations(document):
        if payment is None or payment.is_voided or payment.transaction_id is None:
            continue
        by_payment.setdefault(payment.id, [payment, []])[1].append(alloc)
    jobs = []
    for payment, allocs in by_payment.values():
        txn = db.get(Transaction, payment.transaction_id)
        if txn is not None:
            jobs.append((txn, payment, allocs))
    for credit, txn in _standing_discounts(db, document, invoice):
        jobs.append((txn, credit, None))
    jobs.sort(key=lambda job: (job[0].date, job[0].id))

    rewritten = 0
    for txn, settlement, allocs in jobs:
        if closing is not None and txn.date <= closing:
            if allocs is not None:
                log.info(
                    "Cash-basis lines of payment %s kept as they are: it is on "
                    "or before the closing date",
                    settlement.id,
                )
            continue
        if allocs is None:
            if _rewrite_discount(
                db,
                document,
                settlement,
                txn,
                invoice=invoice,
                control_id=control_id,
            ):
                rewritten += 1
            continue
        payment = settlement
        theirs = _cash_lines_of(db, txn.id)
        mine = [
            ln
            for ln in theirs
            if getattr(ln, link_key) == document.id and ln.account_id != control_id
        ]
        if adopted:
            # the document had no lines of its own before this edit
            old = mine
        else:
            old = _lines_to_rewrite(
                mine,
                theirs,
                len(allocs) == 1 and fully_applied(payment, allocs[0]),
                control_id,
            )
            if old is None:
                log.warning(
                    "Cash-basis lines of payment %s not recomputed: it paid more "
                    "than one document before lines named theirs",
                    payment.id,
                )
                continue
        applied_home = sum(
            (_q(to_home(alloc.amount, rate)) for alloc in allocs), Decimal("0")
        )
        new = _recognition(
            db,
            document,
            invoice=invoice,
            control_id=control_id,
            applied_home=(1 if invoice else -1) * applied_home,
            memo=txn.description or "Payment",
            entry=txn,
        )
        if old:
            audited_bulk_delete(
                db,
                db.query(TransactionLine)
                .filter(TransactionLine.id.in_([ln.id for ln in old]))
                .execution_options(**reading(READ_ALL)),
            )
        _insert_cash_lines(db, txn, new)
        db.flush()
        # keep the entry's cash lines balanced: the control line carries
        # whatever the recognition lines no longer (or newly) offset
        net = sum(
            (
                Decimal(str(ln.credit)) - Decimal(str(ln.debit))
                for ln in _cash_lines_of(db, txn.id)
            ),
            Decimal("0"),
        )
        if net != 0:
            _insert_cash_lines(
                db,
                txn,
                [
                    {
                        "account_id": control_id,
                        "debit": net if net > 0 else Decimal("0"),
                        "credit": -net if net < 0 else Decimal("0"),
                        "description": txn.description or "Payment",
                    }
                ],
            )
        rewritten += 1
        if rewritten_ids is not None:
            rewritten_ids.add(payment.id)
        db.flush()
    db.flush()
    return rewritten


def recompute_invoice_cash_lines(
    db: Session,
    invoice: Invoice,
    *,
    adopted: bool = False,
    rewritten_ids: set | None = None,
) -> int:
    """After an invoice's journal is reposted (an edit, #483): rewrite the
    cash recognition lines of each payment on it. `adopted` is for an invoice
    the QuickBooks Online ledger import had posted: its payments had no
    lines for it, so this writes them."""
    from app.services import returned_checks
    from app.services.accounting import get_ar_account_id

    if _ledger_posted(db, invoice):
        return 0

    # a returned payment's lines were taken back as they stood (#1841)
    returned = returned_checks.live_returns(
        db, [a.payment_id for a in invoice.payment_allocations]
    )

    def allocations(inv):
        return [
            (a.payment, a)
            for a in list(inv.payment_allocations)
            if a.payment_id not in returned
        ]

    def fully_applied(payment, alloc):
        n = (
            db.query(PaymentAllocation)
            .filter(PaymentAllocation.payment_id == payment.id)
            .count()
        )
        return n == 1 and Decimal(str(payment.amount)) == Decimal(str(alloc.amount))

    return _recompute(
        db,
        invoice,
        invoice=True,
        control_id=get_ar_account_id(db),
        allocations=allocations,
        fully_applied=fully_applied,
        adopted=adopted,
        rewritten_ids=rewritten_ids,
    )


def recompute_bill_cash_lines(db: Session, bill: Bill) -> int:
    """The same for a bill's payments after its journal is reposted."""
    rewritten = _recompute_bill_payments(db, bill)
    # a release on the same commitment recognized this bill's held part as
    # its lines stood; rewrite that too
    if bill.po_id is not None and not (bill.retainage_released or 0):
        for release in (
            db.query(Bill)
            .filter(
                Bill.po_id == bill.po_id,
                Bill.id > bill.id,
                Bill.retainage_released > 0,
                Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)),
            )
            .order_by(Bill.id)
        ):
            rewritten += recompute_bill_cash_lines(db, release)
    return rewritten


def _recompute_bill_payments(
    db: Session, bill: Bill, rewritten_ids: set | None = None
) -> int:
    """Rewrite the cash lines of one bill's own payments and discounts, not
    those of the releases on its commitment."""
    from app.services.accounting import get_ap_account_id

    def allocations(b):
        return [(a.bill_payment, a) for a in list(b.payment_allocations)]

    def fully_applied(payment, alloc):
        n = (
            db.query(BillPaymentAllocation)
            .filter(BillPaymentAllocation.bill_payment_id == payment.id)
            .count()
        )
        return n == 1 and Decimal(str(payment.amount)) == Decimal(str(alloc.amount))

    return _recompute(
        db,
        bill,
        invoice=False,
        control_id=get_ap_account_id(db),
        allocations=allocations,
        fully_applied=fully_applied,
        adopted=False,
        rewritten_ids=rewritten_ids,
    )


def recompute_discount_cash_lines(db: Session, document, invoice: bool = True) -> int:
    """After an invoice's or bill's journal is reposted (#665): rewrite the
    cash lines of each early-payment discount standing on it from its lines
    as they now stand, as its payments' are, so the cash basis and the cash
    Sales Tax report (which settles the discount from the document as it
    is) agree to the cent. A discount on or before the closing date keeps
    what it has. Returns the discounts rewritten. The recompute of a
    document's payments rewrites its discounts with them, in order; this
    is the discounts alone."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id

    return _recompute(
        db,
        document,
        invoice=invoice,
        control_id=get_ar_account_id(db) if invoice else get_ap_account_id(db),
        allocations=lambda _document: [],
        fully_applied=lambda _payment, _alloc: False,
        adopted=False,
    )


# ---------------------------------------------------------------------------
# Backfill: a file written before lines carried a basis
# ---------------------------------------------------------------------------


def _has_cash_line(db: Session, transaction_id: int) -> bool:
    return (
        db.query(
            exists().where(
                TransactionLine.transaction_id == transaction_id,
                TransactionLine.basis == BASIS_CASH,
            )
        )
        .execution_options(**reading(READ_ALL))
        .scalar()
    )


def _tag_accrual_entries(db: Session) -> int:
    """Every line of an accrual entry still marked both → accrual."""
    ids = select(Transaction.id).where(
        Transaction.source_type.in_(tuple(ACCRUAL_SOURCE_TYPES))
    )
    q = db.query(TransactionLine).filter(
        TransactionLine.transaction_id.in_(ids),
        TransactionLine.basis == BASIS_BOTH,
    )
    return q.update({TransactionLine.basis: BASIS_ACCRUAL}, synchronize_session=False)


def append_cash_lines(db: Session, txn: Transaction, lines: list[dict]) -> int:
    """Append cash lines to an existing entry: the backfill, and the
    reclass when an unapplied remainder is applied later. Straight inserts
    — the entry is dated and closing-date checked already, and the stored
    balance never takes a cash line — but the lines must balance among
    themselves, as create_journal_entry would insist."""
    from app.services.safe_errors import DataProblem

    out = sum(
        (_q(ln.get("debit", 0)) - _q(ln.get("credit", 0)) for ln in lines),
        Decimal("0"),
    )
    if out != 0:
        raise DataProblem(
            f"The cash-basis lines of this entry are out of balance by ${abs(out):,.2f}"
        )
    return _insert_cash_lines(db, txn, lines)


def _insert_cash_lines(db: Session, txn: Transaction, lines: list[dict]) -> int:
    """Insert cash lines into an entry; the caller keeps the entry's cash
    lines balanced."""
    from app.services.classes_service import default_function_of

    fn_cache: dict = {}
    for line in lines:
        debit = _q(line.get("debit", 0))
        credit = _q(line.get("credit", 0))
        if debit == 0 and credit == 0:
            continue
        class_id = line.get("class_id")
        function = (
            line["function"]
            if "function" in line
            else default_function_of(db, class_id, fn_cache)
        )
        db.add(
            TransactionLine(
                transaction_id=txn.id,
                account_id=line["account_id"],
                debit=debit,
                credit=credit,
                description=line.get("description", ""),
                job_id=line.get("job_id"),
                class_id=class_id,
                function=function,
                cost_code_id=line.get("cost_code_id"),
                cost_type=line.get("cost_type"),
                basis=BASIS_CASH,
                recognizes_invoice_id=line.get(INVOICE_LINK),
                recognizes_bill_id=line.get(BILL_LINK),
            )
        )
    return len(lines)


def _payments_without_cash_lines(db: Session):
    from app.services.returned_checks import returned_ids

    cash_lines = select(TransactionLine.transaction_id).where(
        TransactionLine.basis == BASIS_CASH
    )
    return (
        db.query(Payment)
        .filter(
            Payment.transaction_id.isnot(None),
            Payment.is_voided.isnot(True),
            # its return took back the entry as it stood, with no cash lines
            Payment.id.notin_(returned_ids()),
            Payment.transaction_id.notin_(cash_lines),
        )
        .order_by(Payment.date, Payment.id)
        .execution_options(**reading(READ_ALL))
        .all()
    )


def _bill_payments_without_cash_lines(db: Session):
    cash_lines = select(TransactionLine.transaction_id).where(
        TransactionLine.basis == BASIS_CASH
    )
    return (
        db.query(BillPayment)
        .filter(
            BillPayment.transaction_id.isnot(None),
            BillPayment.is_voided.isnot(True),
            BillPayment.transaction_id.notin_(cash_lines),
        )
        .order_by(BillPayment.date, BillPayment.id)
        .execution_options(**reading(READ_ALL))
        .all()
    )


def _customer_payment_lines(db: Session, payment: Payment, ar_id: int):
    """(entry, cash lines) for a customer payment that has none yet."""
    from app.services.currency import to_home

    txn = db.get(Transaction, payment.transaction_id)
    if txn is None or _has_cash_line(db, txn.id):
        return None, []
    pay_rate = Decimal(str(payment.exchange_rate or 1))
    allocations = (
        db.query(PaymentAllocation)
        .filter(PaymentAllocation.payment_id == payment.id)
        .all()
    )
    applied = []
    applied_total = Decimal("0")
    for alloc in allocations:
        invoice = db.get(Invoice, alloc.invoice_id)
        if invoice is None:
            continue
        applied.append(
            (invoice, to_home(alloc.amount, invoice.exchange_rate or Decimal("1")))
        )
        applied_total += Decimal(str(alloc.amount))
    unapplied = to_home(
        max(Decimal(str(payment.amount)) - applied_total, Decimal("0")), pay_rate
    )
    return txn, customer_payment_cash_lines(
        db, ar_id, applied, unapplied, txn.description or "Payment"
    )


def _bill_payment_lines(db: Session, payment: BillPayment, ap_id: int):
    """(entry, cash lines) for a bill payment that has none yet."""
    from app.services.currency import to_home

    txn = db.get(Transaction, payment.transaction_id)
    if txn is None or _has_cash_line(db, txn.id):
        return None, []
    pay_rate = Decimal(str(payment.exchange_rate or 1))
    allocations = (
        db.query(BillPaymentAllocation)
        .filter(BillPaymentAllocation.bill_payment_id == payment.id)
        .all()
    )
    applied = []
    applied_total = Decimal("0")
    for alloc in allocations:
        bill = db.get(Bill, alloc.bill_id)
        if bill is None:
            continue
        applied.append(
            (bill, to_home(alloc.amount, bill.exchange_rate or Decimal("1")))
        )
        applied_total += Decimal(str(alloc.amount))
    unapplied = to_home(
        max(Decimal(str(payment.amount)) - applied_total, Decimal("0")), pay_rate
    )
    return txn, bill_payment_cash_lines(
        db, ap_id, applied, unapplied, txn.description or "Bill payment"
    )


def add_payment_cash_lines(db: Session, payment: Payment) -> int:
    """Give one posted customer payment its cash lines now, when it has none
    (a payment posted before the invoice it pays had its own entry). Returns
    the number of lines written."""
    from app.services.accounting import get_ar_account_id

    txn, lines = _customer_payment_lines(db, payment, get_ar_account_id(db))
    return append_cash_lines(db, txn, lines) if lines else 0


class _Progress:
    """Counts the backfill's writes and commits every BACKFILL_BATCH of them
    so a big book never holds one long write transaction."""

    def __init__(self, db: Session, on_progress=None):
        self.db = db
        self.pending = 0
        self.failed = 0
        # on_progress(label, done, total) after each payment (#693): the
        # start-up writes it where the desktop launcher reads it.
        self.on_progress = on_progress

    def note(self, text: str, done: int | None = None, total: int | None = None):
        if self.on_progress is None:
            return
        try:
            self.on_progress(text, done, total)
        except Exception:
            pass  # a progress note is never a reason to stop

    def _report(self, label: str, done: int, total: int) -> None:
        self.note(f"Catching up cash-basis lines ({label}s)", done, total)

    def run(self, payments, make_lines, label: str) -> int:
        """Write the cash lines of each payment inside its own savepoint:
        one broken payment is logged by id and skipped, the rest go on."""
        wrote = 0
        payments = list(payments)
        total = len(payments)
        if total:
            self._report(label, 0, total)
        for done, payment in enumerate(payments, start=1):
            if self._one(payment, make_lines, label):
                wrote += 1
            self._report(label, done, total)
        return wrote

    def _one(self, payment, make_lines, label: str) -> bool:
        payment_id = payment.id  # read before a failure expires the row
        try:
            with self.db.begin_nested():
                txn, lines = make_lines(self.db, payment)
                if not lines:
                    return False
                append_cash_lines(self.db, txn, lines)
        except Exception:
            self.failed += 1
            log.exception(
                "Cash-basis backfill skipped %s %s (entry %s)",
                label,
                payment_id,
                getattr(payment, "transaction_id", None),
            )
            return False
        self.pending += 1
        if self.pending >= BACKFILL_BATCH:
            self.db.commit()
            self.pending = 0
        return True


def backfill(db: Session, on_progress=None) -> dict:
    """Tag the accrual entries and write the cash lines of every payment
    that has none (#483). Idempotent: a second run finds nothing. Commits
    as it goes (every BACKFILL_BATCH payments) and a payment that fails is
    logged and skipped, not fatal. Returns counts for the start-up log:
    tagged, payments, bill_payments and failed.

    ``on_progress(label, done, total)``, when given, is called as each
    payment is done (#693): the start-up passes the note the desktop
    launcher reads while it waits."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.control_accounts import MissingControlAccount

    progress = _Progress(db, on_progress)
    progress.note("Tagging accrual lines for cash basis")
    tagged = _tag_accrual_entries(db)
    db.commit()
    payments = bills = 0

    try:
        ar_id = get_ar_account_id(db)
    except MissingControlAccount:
        ar_id = None
    if ar_id is not None:
        payments = progress.run(
            _payments_without_cash_lines(db),
            lambda d, p: _customer_payment_lines(d, p, ar_id),
            "payment",
        )

    try:
        ap_id = get_ap_account_id(db)
    except MissingControlAccount:
        ap_id = None
    if ap_id is not None:
        bills = progress.run(
            _bill_payments_without_cash_lines(db),
            lambda d, p: _bill_payment_lines(d, p, ap_id),
            "bill payment",
        )

    db.commit()
    return {
        "tagged": tagged,
        "payments": payments,
        "bill_payments": bills,
        "failed": progress.failed,
    }


def backfill_after_import(db: Session) -> dict:
    """Give the payments an importer just created their cash lines (#483),
    so the cash reports are right without a restart, and run the once-per-file
    retainage pass (#778) when this file has not had it. Never fails the
    import: a payment that cannot be given cash lines is logged and retried
    at the next start."""
    try:
        done = backfill(db)
    except Exception:
        db.rollback()
        log.exception("Cash-basis backfill after an import failed")
        done = {"tagged": 0, "payments": 0, "bill_payments": 0, "failed": 0}
    _retainage_pass_quietly(db, "an import")
    return done


def _retainage_pass_quietly(db: Session, after: str) -> dict | None:
    """rewrite_retainage_cash_lines, logged, never raising: the caller's
    work (an import, a restore) stands whatever happens here."""
    try:
        redone = rewrite_retainage_cash_lines(db)
    except Exception:
        db.rollback()
        log.exception(
            "The cash-basis lines of retainage payments could not be rewritten "
            "after %s; they are tried again at the next start",
            after,
        )
        return None
    if not redone["already_done"] and (
        redone["payments"] or redone["bill_payments"] or redone["kept_closed"]
    ):
        # Printed as well as logged: the desktop's server process logs WARNING
        # and up, so an INFO line never reached launcher.log after a restore
        # (W-144, the 2.31.14 gate); the start-up line is printed for the same
        # reason (app/main.py).
        sentence = f"{retainage_pass_sentence(redone)} (after {after})"
        print(sentence)
        log.info("%s", sentence)
    return redone


def retainage_pass_sentence(redone: dict) -> str:
    """The start-up log line of the retainage pass (#778)."""
    return (
        "Cash basis and retainage: rewrote the cash lines of %d payment(s) and "
        "%d bill payment(s) to the 2.31.11 rule; %d payment(s) on or before "
        "the closing date were left as they were, unread"
        % (redone["payments"], redone["bill_payments"], redone["kept_closed"])
    )


def catch_up_after_restore(db: Session) -> None:
    """After a backup is restored into the running app: what the start-up
    would do for that file, so an older backup reads right on the cash basis
    without a restart: the backfill (#483), then the retainage pass (#778),
    which a file restored from before it has not had (its settings row came
    back with the backup). Never fails the restore; anything that cannot be
    done now is tried again at the next start."""
    try:
        backfill(db)
    except Exception:
        db.rollback()
        log.exception(
            "The cash-basis lines of the restored books could not be caught up; "
            "they are tried again at the next start"
        )
    _retainage_pass_quietly(db, "a restore")


# ---------------------------------------------------------------------------
# Upgrade pass (#778): retainage payments recorded before 2.31.11
# ---------------------------------------------------------------------------

# The settings row written when the pass has finished with nothing failed:
# a second start finds it and does nothing. Its value is the date it ran.
RETAINAGE_REWRITE_KEY = "cash_basis_retainage_rewrite_done"


def _retainage_documents(db: Session, invoice: bool) -> list:
    """The invoices (or bills) that hold or release retainage and have a
    payment applied, oldest first; void ones left out. Queried directly, so
    a large book with no retainage costs one query."""
    model, alloc, link, inactive = (
        (
            Invoice,
            PaymentAllocation,
            PaymentAllocation.invoice_id,
            (InvoiceStatus.VOID,),
        )
        if invoice
        else (
            Bill,
            BillPaymentAllocation,
            BillPaymentAllocation.bill_id,
            (BillStatus.VOID, BillStatus.DRAFT),
        )
    )
    paid = select(link).where(link.isnot(None))
    return (
        db.query(model)
        .filter(
            model.status.notin_(inactive),
            (model.retainage_held != 0) | (model.retainage_released > 0),
            model.id.in_(paid),
        )
        .order_by(model.id)
        .all()
    )


def _payments_of(db: Session, document, invoice: bool) -> list[tuple]:
    """[(payment id, entry date)] of the posted payments applied to one
    document that are neither void nor returned by the bank."""
    from app.services.returned_checks import returned_ids

    if invoice:
        q = (
            db.query(Payment.id, Transaction.date)
            .join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
            .join(Transaction, Transaction.id == Payment.transaction_id)
            .filter(
                PaymentAllocation.invoice_id == document.id,
                Payment.is_voided.isnot(True),
                Payment.id.notin_(returned_ids()),
            )
        )
    else:
        q = (
            db.query(BillPayment.id, Transaction.date)
            .join(
                BillPaymentAllocation,
                BillPaymentAllocation.bill_payment_id == BillPayment.id,
            )
            .join(Transaction, Transaction.id == BillPayment.transaction_id)
            .filter(
                BillPaymentAllocation.bill_id == document.id,
                BillPayment.is_voided.isnot(True),
            )
        )
    return list(q.distinct().all())


def rewrite_retainage_cash_lines(db: Session, on_progress=None) -> dict:
    """Once per company file, after the upgrade to the 2.31.11 retainage rule
    (#778): rewrite the cash lines of every payment applied to an invoice or
    bill that holds or releases retainage, with the recompute an edit runs,
    so a payment recorded under the old rule reads as a fresh posting does.
    The accrual lines do not move, and a payment on or before the closing
    date keeps its cash lines (a closed year was reported as it stood).

    A document that fails is logged and skipped; the pass is marked done
    only when nothing failed, so the failures are tried again next start.
    Returns counts for the start-up log: payments and bill_payments
    rewritten, kept_closed (on or before the closing date), failed, and
    already_done (the pass ran on an earlier start)."""
    from datetime import date as _date

    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.closing_date import get_closing_date
    from app.services.control_accounts import MissingControlAccount
    from app.services.settings_service import get_setting_raw, set_setting

    out = {
        "payments": 0,
        "bill_payments": 0,
        "kept_closed": 0,
        "failed": 0,
        "already_done": False,
    }
    if get_setting_raw(db, RETAINAGE_REWRITE_KEY):
        out["already_done"] = True
        return out

    progress = _Progress(db, on_progress)
    closing = get_closing_date(db)
    kept: set = set()
    for invoice, key, label in (
        (True, "payments", "payment"),
        (False, "bill_payments", "bill payment"),
    ):
        try:
            get_ar_account_id(db) if invoice else get_ap_account_id(db)
        except MissingControlAccount:
            continue
        documents = _retainage_documents(db, invoice)
        rewritten: set = set()
        note = f"Rewriting the cash-basis lines of retainage {label}s"
        total = len(documents)
        if total:
            progress.note(note, 0, total)
        for done, document in enumerate(documents, start=1):
            document_id = document.id  # read before a failure expires the row
            try:
                mine: set = set()
                with db.begin_nested():
                    payments = _payments_of(db, document, invoice)
                    if invoice:
                        recompute_invoice_cash_lines(db, document, rewritten_ids=mine)
                    else:
                        _recompute_bill_payments(db, document, rewritten_ids=mine)
            except Exception:
                progress.failed += 1
                log.exception(
                    "The cash-basis lines of the payments on %s %s could not be "
                    "rewritten; they are tried again at the next start",
                    "invoice" if invoice else "bill",
                    document_id,
                )
            else:
                # rewritten: what the recompute rewrote (a payment whose older
                # lines it could not tell apart is left, and logged there);
                # kept: on or before the closing date, left unread
                rewritten |= mine
                for payment_id, day in payments:
                    if closing is not None and day <= closing:
                        kept.add((invoice, payment_id))
                progress.pending += 1
                if progress.pending >= BACKFILL_BATCH:
                    db.commit()
                    progress.pending = 0
            progress.note(note, done, total)
        out[key] = len(rewritten)

    out["kept_closed"] = len(kept)
    out["failed"] = progress.failed
    if not progress.failed:
        set_setting(db, RETAINAGE_REWRITE_KEY, _date.today().isoformat())
    db.commit()
    return out


@dataclass(frozen=True)
class LineProblem:
    """One payment, invoice or entry the cash basis reads wrongly. It is
    named by its entry when it has one, else by its own kind and id."""

    amount: Decimal
    why: str
    transaction: Transaction | None = None
    kind: str = ""
    document_id: int | None = None
    number: str = ""


def _money(amount) -> str:
    return f"${abs(_q(amount)):,.2f}"


def line_problems(db: Session, as_of) -> list[LineProblem]:
    """Where the cash-basis lines on file do not fit the payments, on entries
    dated on or before `as_of`. Reads only, a few grouped queries however
    many payments there are. Asked:

    - an invoice's, bill's or credit's entry still counted on both bases;
    - a payment with no cash-basis lines;
    - a payment whose lines recognize of an invoice or bill something other
      than what it paid of it;
    - lines naming an invoice or bill that is not there;
    - an invoice or bill whose own entry counts on both bases although its
      payments recognize it too, so its income or expense is counted twice.

    Not asked: whether a payment's share is split among the document's own
    income, tax and cost accounts as it would be today. That takes every
    settled document's recognition worked out again (`recognition_pool`, some
    queries each), and a right answer can differ from today's by design: a
    late fee added after a payment, and a payment on or before the closing
    date, keep the split they were given."""
    out = _entries_on_both_bases(db, as_of)
    out += _payments_missing_lines(db, as_of)
    out += _lines_beside_what_was_paid(db, as_of, invoice=True)
    out += _lines_beside_what_was_paid(db, as_of, invoice=False)
    out += _lines_of_no_document(db, as_of)
    out += _counted_twice(db, as_of, invoice=True)
    out += _counted_twice(db, as_of, invoice=False)
    return out


def _entries_on_both_bases(db: Session, as_of) -> list[LineProblem]:
    rows = (
        db.query(Transaction, func.sum(TransactionLine.debit))
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .filter(
            Transaction.source_type.in_(tuple(ACCRUAL_SOURCE_TYPES)),
            Transaction.date <= as_of,
            TransactionLine.basis == BASIS_BOTH,
        )
        .group_by(Transaction.id)
        .order_by(Transaction.date, Transaction.id)
        .execution_options(**reading(READ_ALL))
    )
    return [
        LineProblem(
            Decimal(str(amount or 0)),
            "Its entry counts on the cash basis as well as the accrual basis; it "
            "should count there only when it is paid. The next start of "
            "SlowBooks Pro puts it right.",
            transaction=txn,
        )
        for txn, amount in rows
    ]


def _payments_missing_lines(db: Session, as_of) -> list[LineProblem]:
    out = []
    for kind, payments in (
        ("payment", _payments_without_cash_lines(db)),
        ("bill_payment", _bill_payments_without_cash_lines(db)),
    ):
        for p in payments:
            if p.date > as_of or not p.amount:
                continue
            if kind == "payment" and _only_on_imported_invoices(db, p):
                continue
            out.append(
                LineProblem(
                    Decimal(str(p.amount)),
                    "It has no cash-basis lines, so the cash-basis reports leave "
                    "it out. The next start of SlowBooks Pro writes them.",
                    kind=kind,
                    document_id=p.id,
                    number=p.check_number or "",
                )
            )
    return out


def _only_on_imported_invoices(db: Session, payment: Payment) -> bool:
    """Every dollar of it is on invoices the QuickBooks ledger import posted,
    which count on both bases already: it has nothing to recognize."""
    applied = sum((Decimal(str(a.amount)) for a in payment.allocations), Decimal("0"))
    return applied >= Decimal(str(payment.amount)) and all(
        a.invoice is not None and _ledger_posted(db, a.invoice)
        for a in payment.allocations
    )


def _lines_beside_what_was_paid(db: Session, as_of, *, invoice: bool):
    """Per payment and document: what its cash-basis lines recognize beside
    what it was applied for, at the document's own rate."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id
    from app.services.control_accounts import MissingControlAccount
    from app.services.currency import to_home
    from app.services.returned_checks import returned_ids

    if invoice:
        payment, allocation, document = Payment, PaymentAllocation, Invoice
        payment_id, document_id = allocation.payment_id, allocation.invoice_id
        link, kind = TransactionLine.recognizes_invoice_id, "payment"
        other, sign = "invoice", 1
    else:
        payment, allocation, document = BillPayment, BillPaymentAllocation, Bill
        payment_id, document_id = allocation.bill_payment_id, allocation.bill_id
        link, kind = TransactionLine.recognizes_bill_id, "bill_payment"
        other, sign = "bill", -1
    try:
        control_id = get_ar_account_id(db) if invoice else get_ap_account_id(db)
    except MissingControlAccount:
        return []
    standing = [
        payment.is_voided.isnot(True),
        payment.transaction_id.isnot(None),
        payment.date <= as_of,
    ]
    if invoice:
        # a returned payment's lines were taken back by the return's entry
        standing.append(payment.id.notin_(returned_ids()))

    recognized: dict[int, dict] = {}
    for pid, doc_id, amount in (
        db.query(
            payment.id, link, func.sum(TransactionLine.credit - TransactionLine.debit)
        )
        .join(TransactionLine, TransactionLine.transaction_id == payment.transaction_id)
        .filter(
            *standing,
            TransactionLine.basis == BASIS_CASH,
            TransactionLine.account_id != control_id,
        )
        .group_by(payment.id, link)
        .execution_options(**reading(READ_ALL))
    ):
        recognized.setdefault(pid, {})[doc_id] = sign * _q(amount)
    applied: dict[tuple, Decimal] = {}
    for pid, doc_id, amount, rate in (
        db.query(payment_id, document_id, allocation.amount, document.exchange_rate)
        .join(payment, payment.id == payment_id)
        .join(document, document.id == document_id)
        .filter(*standing)
    ):
        key = (pid, doc_id)
        applied[key] = applied.get(key, Decimal("0")) + _q(
            to_home(amount, rate or Decimal("1"))
        )
    wrong = []
    for (pid, doc_id), paid in applied.items():
        lines = recognized.get(pid)
        if not lines:
            continue  # no lines at all: named as missing them
        named = {d for d in lines if d is not None}
        if not named and None in lines:
            # written before a line named its document, or all unapplied
            if len(lines) == 1 and not _all_unapplied(db, pid, invoice):
                continue
        found = lines.get(doc_id, Decimal("0"))
        if found != paid:
            wrong.append((pid, doc_id, paid, found))
    for pid, lines in recognized.items():
        for doc_id, found in lines.items():
            if doc_id is not None and found and (pid, doc_id) not in applied:
                wrong.append((pid, doc_id, Decimal("0"), found))
    out = []
    for pid, doc_id, paid, found in wrong:
        doc = db.get(document, doc_id)
        if doc is None:
            continue  # named by _lines_of_no_document
        if invoice and not found and _ledger_posted(db, doc):
            continue
        p = db.get(payment, pid)
        number = doc.invoice_number if invoice else doc.bill_number
        out.append(
            LineProblem(
                found - paid,
                f"It paid {_money(paid)} of {other} {number}; its cash-basis "
                f"lines count {_money(found)} of it.",
                kind=kind,
                document_id=pid,
                number=p.check_number or "",
            )
        )
    return out


def _all_unapplied(db: Session, payment_id: int, invoice: bool) -> bool:
    """Whether the payment's cash lines are all on the unapplied account."""
    from app.services import system_accounts

    unapplied = system_accounts.find(
        db,
        (
            system_accounts.UNAPPLIED_INCOME_ROLE
            if invoice
            else system_accounts.UNAPPLIED_EXPENSE_ROLE
        ),
    )
    if unapplied is None:
        return False
    payment = db.get(Payment if invoice else BillPayment, payment_id)
    return {
        ln.account_id
        for ln in _cash_lines_of(db, payment.transaction_id)
        if ln.account.account_type
        in (AccountType.INCOME, AccountType.EXPENSE, AccountType.COGS)
    } == {unapplied.id}


def _lines_of_no_document(db: Session, as_of) -> list[LineProblem]:
    out = []
    for link, document, word in (
        (TransactionLine.recognizes_invoice_id, Invoice, "an invoice"),
        (TransactionLine.recognizes_bill_id, Bill, "a bill"),
    ):
        net = func.round(func.sum(TransactionLine.credit - TransactionLine.debit), 2)
        rows = (
            db.query(Transaction, net)
            .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .filter(
                link.isnot(None),
                link.notin_(select(document.id)),
                TransactionLine.basis == BASIS_CASH,
                Transaction.date <= as_of,
            )
            .group_by(Transaction.id)
            .having(net != 0)
            .order_by(Transaction.date, Transaction.id)
            .execution_options(**reading(READ_ALL))
        )
        out += [
            LineProblem(
                Decimal(str(amount)),
                f"Its cash-basis lines count {_money(amount)} of {word} that is "
                "not in the books.",
                transaction=txn,
            )
            for txn, amount in rows
        ]
    return out


def _counted_twice(db: Session, as_of, *, invoice: bool) -> list[LineProblem]:
    """A document whose own entry was not posted as one (a program wrote it,
    under another source): its income or expense counts on both bases, and
    its payments recognize it on the cash basis again."""
    document = Invoice if invoice else Bill
    link = (
        TransactionLine.recognizes_invoice_id
        if invoice
        else TransactionLine.recognizes_bill_id
    )
    paid = select(link).where(link.isnot(None), TransactionLine.basis == BASIS_CASH)
    net = func.round(func.sum(TransactionLine.credit - TransactionLine.debit), 2)
    rows = (
        db.query(document, Transaction, net)
        .join(Transaction, Transaction.id == document.transaction_id)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(
            Transaction.date <= as_of,
            func.coalesce(Transaction.source_type, "").notin_(
                tuple(ACCRUAL_SOURCE_TYPES)
            ),
            TransactionLine.basis == BASIS_BOTH,
            Account.account_type.in_(
                (AccountType.INCOME, AccountType.EXPENSE, AccountType.COGS)
            ),
            document.id.in_(paid),
        )
        .group_by(document.id, Transaction.id)
        .having(net != 0)
        .order_by(document.date, document.id)
        .execution_options(**reading(READ_ALL))
    )
    return [
        LineProblem(
            Decimal(str(amount)),
            f"Its own entry counts {_money(amount)} on the cash basis, and so do "
            "the payments on it: it is counted twice there.",
            kind="invoice" if invoice else "bill",
            document_id=doc.id,
            number=doc.invoice_number if invoice else doc.bill_number,
        )
        for doc, _txn, amount in rows
        if not (invoice and _ledger_posted(db, doc))
    ]


def pending_backfill(db: Session) -> bool:
    """Whether the backfill has anything to do (the tests' check)."""
    untagged = (
        db.query(TransactionLine.id)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            Transaction.source_type.in_(tuple(ACCRUAL_SOURCE_TYPES)),
            TransactionLine.basis == BASIS_BOTH,
        )
        .execution_options(**reading(READ_ALL))
        .first()
    )
    if untagged:
        return True
    return bool(_payments_without_cash_lines(db)) or bool(
        _bill_payments_without_cash_lines(db)
    )


__all__ = [
    "ACCRUAL_SOURCE_TYPES",
    "add_payment_cash_lines",
    "append_cash_lines",
    "apply_reclass_lines",
    "backfill",
    "catch_up_after_restore",
    "bill_payment_cash_lines",
    "company_basis",
    "customer_payment_cash_lines",
    "default_basis_for",
    "pending_backfill",
    "reading",
    "recognition_pool",
    "recompute_bill_cash_lines",
    "recompute_invoice_cash_lines",
    "resolve_basis",
    "rewrite_retainage_cash_lines",
    "unapplied_expense_id",
    "unapplied_income_id",
]
