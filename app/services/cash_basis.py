# ============================================================================
# Reports on a cash basis (#483, docs/design/cash-basis.md).
#
# An invoice's or bill's lines count on the accrual basis only. What a payment
# recognizes of them on the cash basis, the document's income or expense
# prorated to the amount applied, is worked out by the database
# (sbp_cash_ledger, app/db_definitions.py) and written nowhere (#1843). A
# query says which basis it reads with `reading(basis)`, and app/cash_reading
# answers it; this module holds the words, the company's default and what the
# sales reports ask of the cash basis.
# ============================================================================

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.payments import Payment
from app.models.transactions import (
    BASIS_ACCRUAL,
    BASIS_BOTH,
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ACCRUAL,
    READ_CASH,
    Transaction,
    TransactionLine,
)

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
    credit-positive. Read from the cash lines of the invoice's payments (and
    early-payment discounts), dated by their entry: the lines the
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
        .execution_options(**reading(READ_CASH))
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
        .execution_options(**reading(READ_CASH))
    )
    out: dict[int, list] = {}
    for payment, debit, credit in rows:
        amount = Decimal(str(credit or 0)) - Decimal(str(debit or 0))
        entry = out.setdefault(payment.id, [payment, Decimal("0")])
        entry[1] += amount
    return [(p, amount) for p, amount in out.values() if amount != 0]


def unapplied_through(db: Session, after, through) -> dict[str, Decimal]:
    """{"received", "paid"}: what the cash basis counts on the two unapplied
    accounts for the dates after `after` (None: from the start) through
    `through`. `received` is money from customers not applied to an invoice
    by then (Unapplied Cash Payment Income), `paid` is money to vendors not
    applied to a bill (Unapplied Cash Bill Payment Expense); what was applied
    or refunded inside those dates is netted out.

    For the closing-date warning (#1843): a period is filed as the cash
    basis reads it on the day it is closed, so this is the amount that will
    stay on those accounts for that period. Reads only; an account the chart
    has never needed counts as nothing.
    """
    from sqlalchemy import func

    from app.services import system_accounts

    def net(role: str, recognizes, sign: int) -> Decimal:
        account = system_accounts.find(db, role)
        if account is None:
            return Decimal("0")
        query = (
            db.query(
                func.coalesce(func.sum(TransactionLine.credit), 0),
                func.coalesce(func.sum(TransactionLine.debit), 0),
            )
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(
                TransactionLine.basis == BASIS_CASH,
                TransactionLine.account_id == account.id,
                recognizes.is_(None),
                Transaction.date <= through,
            )
        )
        if after is not None:
            query = query.filter(Transaction.date > after)
        credit, debit = query.execution_options(**reading(READ_CASH)).one()
        return sign * (Decimal(str(credit or 0)) - Decimal(str(debit or 0)))

    return {
        "received": net(
            system_accounts.UNAPPLIED_INCOME_ROLE,
            TransactionLine.recognizes_invoice_id,
            1,
        ),
        "paid": net(
            system_accounts.UNAPPLIED_EXPENSE_ROLE,
            TransactionLine.recognizes_bill_id,
            -1,
        ),
    }


def unapplied_income_id(db: Session) -> int:
    """4950, made on first need and remembered by id (#1432)."""
    from app.services import system_accounts

    return system_accounts.ensure(db, system_accounts.UNAPPLIED_INCOME_ROLE).id


def unapplied_expense_id(db: Session) -> int:
    """6990, made on first need and remembered by id (#1432)."""
    from app.services import system_accounts

    return system_accounts.ensure(db, system_accounts.UNAPPLIED_EXPENSE_ROLE).id


def _q(value) -> Decimal:
    from app.services.accounting import _q as quantize

    return quantize(value)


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
