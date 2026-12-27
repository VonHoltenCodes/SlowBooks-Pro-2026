import re
from datetime import date
from datetime import date as dt_date
from decimal import Decimal
from typing import Optional

from fastapi import Depends, HTTPException, Query, Request
from app.schemas.common import StrictModel, WholeCents
from sqlalchemy.orm import Session
from sqlalchemy import func as sqlfunc

from app.database import get_db
from app.services.accounting import _q, taxable_subtotal
from app.models.accounts import Account, AccountType
from app.models.invoices import INVOICE_NOT_POSTED, Invoice, InvoiceStatus
from app.models.contacts import Vendor
from app.routes.reports._router import router
from app.services.payment_terms import document_due_date
from app.services import cash_basis
from app.routes._helpers import refuse_unknown_filters

# accrual, cash, or the company default (#483), as the statements take it
_BASIS_QUERY = Query(
    default=None,
    description="accrual or cash; omitted, the company's default report basis",
)


class _StripeTax:
    """The sales Stripe Tax worked the tax out of (#1692): the taxable amount
    is the one Stripe taxed, not the lines ticked here, and there is no rate
    of ours to show."""

    MARK = "Stripe Tax"

    def __init__(self, db: Session):
        from app.models.stripe_invoices import (
            IN_THE_BOOKS,
            StripeInvoice,
            StripeInvoiceCredit,
        )

        self.invoices = dict(
            db.query(StripeInvoice.invoice_id, StripeInvoice.stripe_taxable).filter(
                StripeInvoice.state.in_(IN_THE_BOOKS)
            )
        )
        self.memos = dict(
            db.query(
                StripeInvoiceCredit.credit_memo_id, StripeInvoiceCredit.taxable
            ).filter(StripeInvoiceCredit.taxable.is_not(None))
        )

    def _found(self, kind: str) -> dict:
        return self.invoices if kind == "invoice" else self.memos

    def taxable(self, kind: str, doc, lines) -> Decimal:
        """What was taxed of the document, when it carries tax."""
        amount = self._found(kind).get(doc.id)
        return taxable_subtotal(lines) if amount is None else _q(amount)

    def cells(self, kind: str, doc, taxable) -> dict:
        """The row's rate, and who worked the tax out when it was not us."""
        if doc.id in self._found(kind):
            return {"tax_rate": None, "tax_worked_out_by": self.MARK}
        return {
            "tax_rate": float(doc.tax_rate or 0) if taxable else None,
            "tax_worked_out_by": None,
        }


class SalesTaxPaymentRequest(StrictModel):
    # `dt_date`, not `date`: inside the class body the field named `date`
    # shadows the type, so `Optional[date]` became `Optional[None]` and every
    # real date was refused with "date: Input should be None" (2.17.3).
    date: Optional[dt_date] = None
    amount: WholeCents("A sales tax payment")
    pay_from_account_id: int
    check_number: Optional[str] = ""
    reference: Optional[str] = None
    # The part of the tax an agency lets the seller keep for collecting it
    # (#1830): it clears from Sales Tax Payable with the payment and lands in
    # the income account named, so the payable does not keep it forever.
    collection_allowance: Optional[WholeCents("A collection allowance")] = None
    allowance_account_id: Optional[int] = None


@router.get("/sales-tax")
def sales_tax_report(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: str = _BASIS_QUERY,
    db: Session = Depends(get_db),
):
    """Sales Tax report: the tax charged on sales less the tax given back on
    credit memos, in the company's currency, checked against Sales Tax
    Payable (2200).

    Credit memos were left out (2.17.3, macbase1 F16), so the report read
    higher than 2200 by the tax on every return. A document with nothing
    taxable carries no rate: an all-labour invoice is not "8.25%, $0.00".
    """
    if not start_date:
        start_date = date(date.today().year, 1, 1)
    if not end_date:
        end_date = date.today()
    basis = cash_basis.resolve_basis(db, basis if isinstance(basis, str) else None)
    if basis == "cash":
        return _sales_tax_cash(db, start_date, end_date)

    # Eager load avoids an N+1 on .customer in the loops below. Lines are
    # not loaded with the documents: only a document that charges tax needs
    # them (for its taxable base), so they are fetched for those alone below.
    from sqlalchemy.orm import joinedload

    from app.models.credit_memos import CreditMemo, CreditMemoLine, CreditMemoStatus
    from app.models.invoices import InvoiceLine
    from app.services.currency import to_home

    invoices = (
        db.query(Invoice)
        .options(joinedload(Invoice.customer))
        .filter(Invoice.date >= start_date, Invoice.date <= end_date)
        .filter(Invoice.status.notin_(INVOICE_NOT_POSTED))
        .all()
    )
    # A write-off forgives a balance to Bad Debt; it returns no goods and
    # carries no tax, so it is not a sale reversed.
    memos = (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.customer))
        .filter(CreditMemo.date >= start_date, CreditMemo.date <= end_date)
        .filter(CreditMemo.status != CreditMemoStatus.VOID)
        .filter(CreditMemo.is_write_off.isnot(True))
        # nor is an early-payment discount (#664)
        .filter(CreditMemo.discount_payment_id.is_(None))
        .all()
    )

    def _lines_of(model, fk, ids):
        out: dict[int, list] = {}
        ids = list(ids)
        for i in range(0, len(ids), 5000):
            for ln in db.query(model).filter(fk.in_(ids[i : i + 5000])):
                out.setdefault(getattr(ln, fk.key), []).append(ln)
        return out

    inv_lines = _lines_of(
        InvoiceLine,
        InvoiceLine.invoice_id,
        (
            inv.id
            for inv in invoices
            if to_home(inv.tax_amount or 0, Decimal(str(inv.exchange_rate or 1))) > 0
        ),
    )
    memo_lines = _lines_of(
        CreditMemoLine,
        CreditMemoLine.credit_memo_id,
        (cm.id for cm in memos if _q(cm.tax_amount or 0) > 0),
    )

    stripe_tax = _StripeTax(db)
    rows = []
    for inv in invoices:
        # Booked amounts: a foreign-currency invoice posts to the ledger at
        # its exchange rate, and the tax is owed in the company's currency.
        fx = Decimal(str(inv.exchange_rate or 1))
        tax = to_home(inv.tax_amount or 0, fx)
        # Only the taxable lines form the base (a labor line on a
        # customer-owned device sits beside a taxed part).
        taxable = (
            to_home(stripe_tax.taxable("invoice", inv, inv_lines.get(inv.id, [])), fx)
            if tax > 0
            else _q(0)
        )
        subtotal = to_home(inv.subtotal or 0, fx)
        rows.append(("invoice", inv, inv.invoice_number, subtotal, taxable, tax))
    for cm in memos:
        tax = _q(cm.tax_amount or 0)
        taxable = (
            stripe_tax.taxable("credit_memo", cm, memo_lines.get(cm.id, []))
            if tax > 0
            else _q(0)
        )
        subtotal = _q(cm.subtotal or 0)
        rows.append(("credit_memo", cm, cm.memo_number, -subtotal, -taxable, -tax))
    rows.sort(key=lambda r: (r[1].date, r[0] != "invoice", str(r[2])))

    items = []
    exempt = _ExemptSales(db)
    for kind, doc, number, subtotal, taxable, tax in rows:
        items.append(
            {
                "type": kind,
                "date": doc.date.isoformat(),
                "number": number,
                "invoice_number": number if kind == "invoice" else None,
                "memo_number": number if kind == "credit_memo" else None,
                "customer_name": doc.customer.name if doc.customer else "",
                "subtotal": float(subtotal),
                "taxable": float(taxable),
                **stripe_tax.cells(kind, doc, taxable),
                "tax_amount": float(tax),
                "exempt_reason": exempt.add(doc, subtotal - taxable),
            }
        )

    total_sales = sum((r[3] for r in rows), Decimal(0))
    total_taxable = sum((r[4] for r in rows), Decimal(0))
    tax_on_sales = sum((r[5] for r in rows if r[0] == "invoice"), Decimal(0))
    tax_credited = -sum((r[5] for r in rows if r[0] == "credit_memo"), Decimal(0))
    total_tax = tax_on_sales - tax_credited

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "items": items,
        "total_sales": float(total_sales),
        "total_taxable": float(total_taxable),
        "total_non_taxable": float(total_sales - total_taxable),
        "tax_on_sales": float(tax_on_sales),
        "tax_credited": float(tax_credited),
        "total_tax": float(total_tax),
        "exempt_sales": exempt.rows(),
        "ledger": _sales_tax_ledger(db, start_date, end_date, total_tax),
        "use_tax": _use_tax_section(db, start_date, end_date),
        "basis": "accrual",
        "basis_note": None,
    }


def _sales_tax_cash(db: Session, start_date, end_date):
    """The report on the cash basis (#483): the tax collected on money
    received in the dates, each payment's allocation to an invoice taking
    that invoice's sales, taxable amount and tax by the running-total rule
    its own 2200 cash lines were written by (#804): the rounded share of
    all that has been settled less what the earlier settlements took, so a
    fully paid invoice reads its whole tax, as 2200 does. Credit
    memos are accrual documents, not counted while no cash moved for them;
    one paid back to the customer (#1840) takes back its sales and tax on
    the refund's date, in the proportion refunded.
    An early-payment discount is the exception (#664): it settles its share
    as a payment does, and its cash lines take that share of the tax. A
    payment the bank returned (#1841) takes back what it brought in, on the
    day of the return."""
    from sqlalchemy.orm import joinedload, selectinload

    from app.models.payments import Payment, PaymentAllocation
    from app.services.currency import to_home
    from app.services.returned_checks import ReturnedCheck, live_returns

    payments = (
        db.query(Payment)
        .options(
            selectinload(Payment.allocations)
            .joinedload(PaymentAllocation.invoice)
            .options(joinedload(Invoice.customer), selectinload(Invoice.lines))
        )
        .filter(Payment.date >= start_date, Payment.date <= end_date)
        .filter(Payment.is_voided.isnot(True))
        .all()
    )
    # An early-payment discount settles its share of an invoice with no
    # cash, and the cash basis recognizes it as it does a payment (#664),
    # so the discount takes its share of the sales and the tax here too.
    from app.models.credit_memos import CreditMemo, CreditMemoStatus

    discounts = (
        db.query(CreditMemo)
        .options(
            joinedload(CreditMemo.original_invoice).options(
                joinedload(Invoice.customer), selectinload(Invoice.lines)
            )
        )
        .filter(CreditMemo.discount_payment_id.isnot(None))
        .filter(CreditMemo.status != CreditMemoStatus.VOID)
        .filter(CreditMemo.date >= start_date, CreditMemo.date <= end_date)
        .all()
    )
    settled = [
        (pay, alloc.invoice, alloc.amount)
        for pay in payments
        for alloc in pay.allocations
    ] + [(cm, cm.original_invoice, cm.total) for cm in discounts]
    in_dates = {(type(pay).__name__, pay.id) for pay, _inv, _amount in settled}
    returns = {
        r.payment_id: r
        for r in live_returns(db).values()
        if start_date <= r.date <= end_date
    }
    if returns:
        settled += [
            (alloc.payment, alloc.invoice, alloc.amount)
            for alloc in db.query(PaymentAllocation).filter(
                PaymentAllocation.payment_id.in_(sorted(returns))
            )
        ]
        in_dates |= {("ReturnedCheck", r.id) for r in returns.values()}
    invoices = {
        inv.id: inv
        for _pay, inv, _amount in settled
        if inv is not None and inv.status != InvoiceStatus.VOID
    }
    settlements = _settlements_of(db, list(invoices))
    filed = _filed_tax(db)
    stripe_tax = _StripeTax(db)
    rows = []
    for inv in invoices.values():
        fx = Decimal(str(inv.exchange_rate or 1))
        # The base the payment's own cash lines were prorated on: the
        # invoice's amount due when it was issued, net of the retainage
        # it holds back and with any it releases (a pay application's,
        # #555). Dividing by the invoice total read less tax than 2200's
        # cash lines took on a retainage invoice (2.30.0 gate NEW-184).
        due = to_home(
            Decimal(str(inv.total or 0))
            - Decimal(str(inv.retainage_held or 0))
            + Decimal(str(inv.retainage_released or 0)),
            fx,
        )
        if due == 0:
            continue
        tax_full = to_home(inv.tax_amount or 0, fx)
        taxable_full = (
            to_home(stripe_tax.taxable("invoice", inv, inv.lines), fx)
            if tax_full > 0
            else _q(0)
        )
        subtotal_full = to_home(inv.subtotal or 0, fx)
        # Each settlement takes the rounded running total less what the
        # ones before it took (#804), as its cash lines do, so a fully
        # settled invoice reads its whole tax here and on 2200. The ones
        # before the dates count toward the running total, unlisted. A
        # returned payment takes the running total back down (#1843). One in
        # a closed period took the tax that was filed.
        fulls = (subtotal_full, taxable_full, tax_full)
        prior = Decimal("0")
        taken = [Decimal("0")] * 3
        for moved, applied in settlements[inv.id]:
            applied = to_home(applied, fx)
            if applied == 0:
                continue
            returned = isinstance(moved, ReturnedCheck)
            prior += -applied if returned else applied
            shares = [
                cash_basis.running_share(full, Decimal("0"), prior, due) - so_far
                for full, so_far in zip(fulls, taken)
            ]
            entry_id = moved.id if returned else moved.transaction_id
            if (entry_id, inv.id) in filed:
                # in two parts when one payment settled it twice
                shares[2] = filed.pop((entry_id, inv.id))
                filed[(entry_id, inv.id)] = Decimal("0")
            taken = [a + b for a, b in zip(taken, shares)]
            if (type(moved).__name__, moved.id) in in_dates:
                rows.append(("invoice", moved, inv, *shares))
    rows += _refunded_memo_rows(db, start_date, end_date, stripe_tax)
    rows.sort(key=lambda r: (r[1].date, r[1].id, _document_number(r[0], r[2])))

    exempt = _ExemptSales(db)
    items = [
        {
            "type": kind,
            "date": moved.date.isoformat(),
            "number": _document_number(kind, doc),
            "invoice_number": doc.invoice_number if kind == "invoice" else None,
            "memo_number": doc.memo_number if kind == "credit_memo" else None,
            "customer_name": doc.customer.name if doc.customer else "",
            "subtotal": float(subtotal),
            "taxable": float(taxable),
            **stripe_tax.cells(kind, doc, taxable),
            "tax_amount": float(tax),
            "exempt_reason": exempt.add(doc, subtotal - taxable),
        }
        for kind, moved, doc, subtotal, taxable, tax in rows
    ]
    total_sales = sum((r[3] for r in rows), Decimal(0))
    total_taxable = sum((r[4] for r in rows), Decimal(0))
    tax_on_sales = sum((r[5] for r in rows if r[0] == "invoice"), Decimal(0))
    tax_credited = -sum((r[5] for r in rows if r[0] == "credit_memo"), Decimal(0))
    total_tax = tax_on_sales - tax_credited
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "items": items,
        "total_sales": float(total_sales),
        "total_taxable": float(total_taxable),
        "total_non_taxable": float(total_sales - total_taxable),
        "tax_on_sales": float(tax_on_sales),
        "tax_credited": float(tax_credited),
        "total_tax": float(total_tax),
        "exempt_sales": exempt.rows(),
        "ledger": _sales_tax_ledger(db, start_date, end_date, total_tax, "cash"),
        "use_tax": _use_tax_section(db, start_date, end_date, "cash"),
        "basis": "cash",
        "basis_note": cash_basis.receivable_note(db, end_date, "cash"),
    }


def _filed_tax(db: Session) -> dict[tuple[int, int], Decimal]:
    """{(entry, invoice id): the tax}: what a closed period's settlements took
    of each invoice's sales tax, as filed (cash_filing.py). An edit of the
    invoice since then does not move it."""
    from sqlalchemy import case

    from app.models.transactions import BASIS_CASH, Transaction, TransactionLine
    from app.services.control_accounts import find

    tax_id = find(db, "2200")
    if tax_id is None:
        return {}
    rows = (
        db.query(
            TransactionLine.transaction_id,
            TransactionLine.recognizes_invoice_id,
            sqlfunc.sum(
                case(
                    (
                        TransactionLine.account_id == tax_id,
                        TransactionLine.credit - TransactionLine.debit,
                    ),
                    else_=0,
                )
            ),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            Transaction.cash_lines_filed.isnot(None),
            TransactionLine.basis == BASIS_CASH,
            TransactionLine.recognizes_invoice_id.isnot(None),
        )
        .group_by(TransactionLine.transaction_id, TransactionLine.recognizes_invoice_id)
        .execution_options(**cash_basis.reading("cash"))
    )
    return {(entry, invoice): _q(tax) for entry, invoice, tax in rows}


def _document_number(kind: str, doc) -> str:
    return str(doc.invoice_number if kind == "invoice" else doc.memo_number)


def _refunded_memo_rows(
    db: Session, start_date, end_date, stripe_tax: _StripeTax
) -> list[tuple]:
    """The cash basis's rows for credit memos paid back to their customers in
    the dates (#1840), as _sales_tax_cash builds an invoice's, each negative:
    ("credit_memo", refund, memo, sales, taxable, tax). Refunds in parts take
    the running total's share, as their cash lines do."""
    from sqlalchemy.orm import joinedload, selectinload

    from app.models.credit_memos import CreditMemo
    from app.services.customer_refunds import CREDIT_MEMO_REFUND, live_refunds

    by_memo: dict[int, list] = {}
    for refund in live_refunds(db, CREDIT_MEMO_REFUND):
        by_memo.setdefault(refund.document_id, []).append(refund)
    wanted = [
        i
        for i, refunds in by_memo.items()
        if any(start_date <= r.date <= end_date for r in refunds)
    ]
    if not wanted:
        return []
    rows = []
    for cm in (
        db.query(CreditMemo)
        .options(joinedload(CreditMemo.customer), selectinload(CreditMemo.lines))
        .filter(CreditMemo.id.in_(wanted))
    ):
        total = _q(cm.total or 0)
        if total == 0:
            continue
        tax_full = _q(cm.tax_amount or 0)
        taxable_full = (
            stripe_tax.taxable("credit_memo", cm, cm.lines) if tax_full > 0 else _q(0)
        )
        full = (_q(cm.subtotal or 0), taxable_full, tax_full)
        prior = Decimal("0")
        # in the order the cash basis settles them in
        for refund in sorted(by_memo[cm.id], key=lambda r: (r.date, r.id)):
            shares = [
                -cash_basis.running_share(f, prior, refund.amount, total) for f in full
            ]
            prior += refund.amount
            if start_date <= refund.date <= end_date:
                rows.append(("credit_memo", refund, cm, *shares))
    return rows


class _ExemptSales:
    """The report's Exempt sales section (#864): each sale's untaxed amount
    (its sales less its taxable amount, so the section adds up to the
    Non-taxable sales line) under the reason it is untaxed: the kind on the
    document's own copy of its job's certificate when the sale is exempt as
    a whole, no certificate on file when it has no copy, or lines left
    untaxed one by one on a taxed sale (services/tax_exemption.exempt_reason).
    The copy is the document's, so an edit of the job never moves a sale
    already made to another reason."""

    def __init__(self, db: Session):
        self.db = db
        self.amounts: dict[str, Decimal] = {}

    def add(self, doc, untaxed) -> Optional[str]:
        from app.services.tax_exemption import exempt_reason

        untaxed = _q(untaxed)
        if untaxed == 0:
            return None
        reason = exempt_reason(doc)
        self.amounts[reason] = self.amounts.get(reason, Decimal(0)) + untaxed
        return reason

    def rows(self) -> list[dict]:
        from app.services.tax_exemption import EXEMPT_REASON_LABELS, EXEMPT_REASONS

        return [
            {
                "reason": reason,
                "label": EXEMPT_REASON_LABELS[reason],
                "amount": float(self.amounts[reason]),
            }
            for reason in EXEMPT_REASONS
            if self.amounts.get(reason, Decimal(0)) != 0
        ]


def _entry_id(moved) -> int:
    """The ledger entry of what settled an invoice; a return is its own."""
    return getattr(moved, "transaction_id", moved.id) or 0


def _settlements_of(db: Session, invoice_ids) -> dict:
    """{invoice id: [(payment, its return or discount credit memo, amount)]}:
    what settles part of each invoice and stands, in the order it was entered
    (date, then entry), which is the order its cash lines are settled in
    (#804). A returned payment (#1841) is there twice: received, and taken
    back whole."""
    from app.models.credit_memos import CreditMemo, CreditMemoStatus
    from app.models.payments import Payment, PaymentAllocation
    from app.services.returned_checks import live_returns

    out: dict = {i: [] for i in invoice_ids}
    if not out:
        return out
    returns = live_returns(db)
    given_back: dict = {}
    for alloc, pay in (
        db.query(PaymentAllocation, Payment)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .filter(
            PaymentAllocation.invoice_id.in_(out),
            Payment.is_voided.isnot(True),
        )
        .order_by(PaymentAllocation.id)
    ):
        amount = Decimal(str(alloc.amount or 0))
        out[alloc.invoice_id].append((pay, amount))
        if pay.id in returns:
            key = (alloc.invoice_id, pay.id)
            given_back[key] = given_back.get(key, Decimal("0")) + amount
    for (invoice_id, payment_id), amount in given_back.items():
        out[invoice_id].append((returns[payment_id], amount))
    for cm in (
        db.query(CreditMemo)
        .filter(
            CreditMemo.original_invoice_id.in_(out),
            CreditMemo.discount_payment_id.isnot(None),
            CreditMemo.status != CreditMemoStatus.VOID,
        )
        .order_by(CreditMemo.id)
    ):
        out[cm.original_invoice_id].append((cm, Decimal(str(cm.total or 0))))
    for settlements in out.values():
        settlements.sort(key=lambda s: (s[0].date, _entry_id(s[0])))
    return out


def _sales_tax_ledger(
    db: Session, start_date, end_date, total_tax: Decimal, basis: str = "accrual"
):
    """What Sales Tax Payable (2200) says for the same period: the tax posted
    to it (sales and credit memos, and anything else that touched it), the
    payments made, the balance owed at the end date, and how far the posted
    tax is from the report's total. A difference names a posting the report
    cannot see: tax on a bill, a journal entry, a void of an earlier sale."""
    from sqlalchemy import or_

    from app.models.transactions import Transaction, TransactionLine
    from app.services import control_accounts

    tax_id = control_accounts.find(db, "2200")
    if tax_id is None:
        return None
    account = db.get(Account, tax_id)

    def owed(*conds) -> Decimal:
        dr, cr = (
            db.query(
                sqlfunc.coalesce(sqlfunc.sum(TransactionLine.debit), 0),
                sqlfunc.coalesce(sqlfunc.sum(TransactionLine.credit), 0),
            )
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id == tax_id, *conds)
            .execution_options(**cash_basis.reading(basis))
            .one()
        )
        return _q(Decimal(str(cr)) - Decimal(str(dr)))

    in_period = (Transaction.date >= start_date, Transaction.date <= end_date)
    payment = Transaction.source_type == "sales_tax_payment"
    posted = owed(*in_period, or_(Transaction.source_type.is_(None), ~payment))
    # Tax paid to suppliers that bills and vendor credits posted here before
    # 2.18 (it is part of a purchase's cost now, never Sales Tax Payable).
    # Named so the difference it causes is explained, with the correction.
    purchase = Transaction.source_type.in_(
        ("bill", "bill_void", "vendor_credit", "vendor_credit_void")
    )
    # A payment clears what was sent and the collection allowance kept
    # (#1830) from the account together; the two are told apart here.
    cleared = -owed(*in_period, payment)
    allowance = _q(
        Decimal(
            str(
                db.query(sqlfunc.coalesce(sqlfunc.sum(TransactionLine.credit), 0))
                .join(Transaction, TransactionLine.transaction_id == Transaction.id)
                .join(Account, TransactionLine.account_id == Account.id)
                .filter(
                    payment,
                    *in_period,
                    TransactionLine.account_id != tax_id,
                    Account.bank_kind.is_(None),
                )
                .execution_options(**cash_basis.reading(basis))
                .scalar()
            )
        )
    )
    return {
        "account_number": account.account_number,
        "account_name": account.name,
        "tax_posted": float(posted),
        "payments": float(_q(cleared - allowance)),
        "collection_allowance": float(allowance),
        "balance": float(owed(Transaction.date <= end_date)),
        "difference": float(_q(total_tax - posted)),
        "purchase_tax": float(-owed(*in_period, purchase)),
        "purchase_tax_to_date": float(-owed(Transaction.date <= end_date, purchase)),
    }


# The entries that accrue use tax on 2220 Use Tax Payable: the bills that
# post it, their voids and edits, and (on the cash basis) the bill payments
# that recognize it. Any other debit to 2220 is the tax paid to the agency.
_USE_TAX_ACCRUING = (
    "bill",
    "bill_void",
    "bill_edit",
    "bill_payment",
    "bill_payment_void",
)


def _use_tax_section(db: Session, start_date, end_date, basis: str = "accrual"):
    """The Use tax section (construction): the use tax material bills accrued
    on 2220 Use Tax Payable in the dates, line by line, what was paid, and
    the balance owed at the end date. None for a company that is not
    construction and whose 2220 never moved (a report read creates nothing)."""
    from sqlalchemy import and_, or_

    from app.models.bills import Bill
    from app.models.jobs import Job
    from app.models.transactions import Transaction, TransactionLine
    from app.services.purchase_posting import use_tax_rate
    from app.services.terminology import terms_from_db

    from app.services import system_accounts

    # 2220 under any name it was renamed to (#1432); a read creates nothing
    account = system_accounts.find(db, system_accounts.construction("2220"))
    construction = terms_from_db(db).is_construction
    if account is None:
        return None if not construction else _empty_use_tax(db, use_tax_rate)

    def lines(*conds):
        return (
            db.query(TransactionLine, Transaction)
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id == account.id, *conds)
            .execution_options(**cash_basis.reading(basis))
        )

    accruing = Transaction.source_type.in_(_USE_TAX_ACCRUING)
    paying = or_(Transaction.source_type.is_(None), ~accruing)
    in_period = and_(Transaction.date >= start_date, Transaction.date <= end_date)

    def net(query) -> Decimal:
        return _q(
            sum(
                (
                    Decimal(str(tl.credit or 0)) - Decimal(str(tl.debit or 0))
                    for tl, _t in query
                ),
                Decimal("0"),
            )
        )

    if not construction and not lines().first():
        return None
    items = []
    for tl, txn in lines(in_period, accruing).order_by(
        Transaction.date, TransactionLine.id
    ):
        # a bill's own entries carry its id; a payment's carry the payment's
        on_bill = txn.source_type in ("bill", "bill_void", "bill_edit")
        bill = db.get(Bill, txn.source_id) if on_bill and txn.source_id else None
        job = db.get(Job, tl.job_id) if tl.job_id else None
        items.append(
            {
                "date": txn.date.isoformat(),
                "type": txn.source_type,
                "bill_id": bill.id if bill else None,
                "bill_number": bill.bill_number if bill else None,
                "vendor_name": bill.vendor.name if bill and bill.vendor else "",
                "job_name": job.name if job else "",
                "description": re.sub(r" \([\d.]+%\)$", "", tl.description or ""),
                "rate": _booked_use_tax_rate(tl.description),
                "amount": float(
                    _q(Decimal(str(tl.credit or 0)) - Decimal(str(tl.debit or 0)))
                ),
            }
        )
    return {
        "account_id": account.id,
        "account_number": account.account_number,
        "account_name": account.name,
        "rate": float(use_tax_rate(db)),
        "items": items,
        "accrued": float(net(lines(in_period, accruing))),
        "paid": float(-net(lines(in_period, paying))),
        "balance": float(net(lines(Transaction.date <= end_date))),
    }


def _booked_use_tax_rate(memo: Optional[str]):
    """The rate (a fraction) an accrual was booked at, read from the "(6.5%)"
    its memo ends with; None for an entry that does not carry one."""
    match = re.search(r"\(([\d.]+)%\)$", memo or "")
    if match is None:
        return None
    return float(Decimal(match.group(1)) / Decimal("100"))


def _empty_use_tax(db: Session, use_tax_rate):
    """A construction company whose 2220 does not exist yet: nothing accrued."""
    return {
        "account_id": None,
        "account_number": None,
        "account_name": "Use Tax Payable",
        "rate": float(use_tax_rate(db)),
        "items": [],
        "accrued": 0.0,
        "paid": 0.0,
        "balance": 0.0,
    }


# ── Sales Tax: Print, Save PDF and Save CSV (#806) ───────────────────────


def _sales_tax_period(data: dict) -> str:
    period = f"{data['start_date']} — {data['end_date']}"
    period += cash_basis.basis_words(data.get("basis"))
    return period


def _sales_tax_sections(data: dict, t) -> list[dict]:
    """The Sales Tax report on the report PDF theme: the screen's rows (an
    invoice or credit memo each, a credit memo's figures negative), its
    totals and the check against Sales Tax Payable; then the Use tax
    section when the screen shows one."""
    from app.routes.reports.financial import _money
    from app.services.pdf_service import _format_tax_percent

    rows = []
    for i in data["items"]:
        number = i["number"] or ""
        if i["type"] == "credit_memo":
            number = f"{number} (credit memo)"
        rows.append(
            {
                "cells": [
                    i["date"],
                    number,
                    i["customer_name"],
                    _money(i["subtotal"]),
                    _money(i["taxable"]),
                    (
                        i.get("tax_worked_out_by") or ""
                        if i["tax_rate"] is None
                        else f"{_format_tax_percent(i['tax_rate'])}%"
                    ),
                    _money(i["tax_amount"]),
                ]
            }
        )
    rows.append(
        {
            "cells": [
                "Total",
                "",
                "",
                _money(data["total_sales"]),
                _money(data["total_taxable"]),
                "",
                _money(data["total_tax"]),
            ],
            "style": "grand-total",
        }
    )
    blank = ["", "", "", "", "", ""]
    rows.append(
        {
            "cells": [
                "Non-taxable sales",
                "",
                "",
                _money(data["total_non_taxable"]),
                "",
                "",
                "",
            ]
        }
    )
    rows.append({"cells": ["Tax on sales", *blank[:5], _money(data["tax_on_sales"])]})
    rows.append(
        {
            "cells": [
                "Less tax on credit memos",
                *blank[:5],
                _money(data["tax_credited"]),
            ]
        }
    )
    rows.append(
        {
            "cells": ["Tax collected", *blank[:5], _money(data["total_tax"])],
            "style": "subtotal",
        }
    )
    ledger = data.get("ledger")
    exempt_rows = [
        {"cells": [e["label"], _money(e["amount"])]}
        for e in data.get("exempt_sales") or []
    ]
    notes = [data.get("basis_note")] if data.get("basis_note") else []
    if ledger:
        name = " ".join(
            p for p in (ledger["account_number"], ledger["account_name"]) if p
        )
        rows.append(
            {"cells": [f"{name}: tax posted", *blank[:5], _money(ledger["tax_posted"])]}
        )
        rows.append(
            {
                "cells": [
                    "Difference from this report",
                    *blank[:5],
                    _money(ledger["difference"]),
                ]
            }
        )
        rows.append(
            {"cells": ["Paid this period", *blank[:5], _money(ledger["payments"])]}
        )
        # only a period with an allowance has the row: every other page
        # prints as it did
        if abs(Decimal(str(ledger.get("collection_allowance") or 0))) >= Decimal(
            "0.005"
        ):
            rows.append(
                {
                    "cells": [
                        "Collection allowance kept",
                        *blank[:5],
                        _money(ledger["collection_allowance"]),
                    ]
                }
            )
        rows.append(
            {
                "cells": [
                    f"Owed at {data['end_date']}",
                    *blank[:5],
                    _money(ledger["balance"]),
                ],
                "style": "subtotal",
            }
        )
        if abs(Decimal(str(ledger["difference"]))) >= Decimal("0.005"):
            notes.append(
                f"{name} differs from this report by {_money(ledger['difference'])}. "
                "Something other than a sale or credit memo posted to the account "
                "in these dates (tax on a bill, a journal entry, a void of an "
                "earlier sale)."
            )
    sections = [
        {
            "title": "Sales Tax Report",
            "period": _sales_tax_period(data),
            "columns": [
                "Date",
                f"{t('Invoice')} / Credit Memo",
                t("Customer"),
                "Sales",
                "Taxable",
                "Rate",
                "Tax",
            ],
            "text_columns": 3,
            "rows": rows,
            "note": " ".join(notes) or None,
        }
    ]
    if exempt_rows:
        # by reason, as the state returns ask for them (#864)
        exempt_rows.append(
            {
                "cells": ["Total exempt sales", _money(data["total_non_taxable"])],
                "style": "grand-total",
            }
        )
        sections.append(
            {
                "title": "Exempt Sales",
                "period": _sales_tax_period(data),
                "columns": ["Reason", "Sales"],
                "text_columns": 1,
                "rows": exempt_rows,
            }
        )
    use = data.get("use_tax")
    if use:
        use_rows = [
            {
                "cells": [
                    i["date"],
                    (i["bill_number"] or "")
                    + (" (void)" if i["type"] == "bill_void" else ""),
                    i["vendor_name"],
                    i["job_name"],
                    i["description"],
                    "" if i["rate"] is None else f"{_format_tax_percent(i['rate'])}%",
                    _money(i["amount"]),
                ]
            }
            for i in use["items"]
        ]
        use_rows.append({"cells": ["Accrued", *blank[:5], _money(use["accrued"])]})
        use_rows.append({"cells": ["Paid", *blank[:5], _money(use["paid"])]})
        use_rows.append(
            {
                "cells": [
                    f"Owed at {data['end_date']}",
                    *blank[:5],
                    _money(use["balance"]),
                ],
                "style": "grand-total",
            }
        )
        sections.append(
            {
                "title": "Use Tax",
                "period": _sales_tax_period(data),
                "columns": [
                    "Date",
                    "Bill",
                    "Vendor",
                    t("Job"),
                    "Line",
                    "Rate",
                    "Use tax",
                ],
                "text_columns": 5,
                "rows": use_rows,
            }
        )
    return sections


@router.get("/sales-tax/pdf")
def sales_tax_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: str = _BASIS_QUERY,
    db: Session = Depends(get_db),
):
    """The Sales Tax report as a PDF (#806): the period, the basis, the
    screen's rows and totals, and the check against Sales Tax Payable."""
    from app.routes.reports.financial import _pdf_response
    from app.services.terminology import terms_from_db

    data = sales_tax_report(start_date, end_date, basis, db)
    return _pdf_response(
        _sales_tax_sections(data, terms_from_db(db)),
        db,
        f"sales-tax_{data['start_date']}_{data['end_date']}.pdf",
    )


@router.get("/sales-tax/csv")
def sales_tax_csv_route(
    request: Request,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: str = _BASIS_QUERY,
    db: Session = Depends(get_db),
):
    """The Sales Tax report as a spreadsheet (#806): one row per invoice or
    credit memo, then the totals and the check against Sales Tax Payable."""
    from app.routes.reports.financial import _company_name, _csv_download
    from app.services.ledger_exports import sales_tax_csv

    data = sales_tax_report(start_date, end_date, basis, db)
    return _csv_download(
        sales_tax_csv(data, _company_name(db)),
        f"sales-tax_{data['start_date']}_{data['end_date']}.csv",
        request,
    )


@router.post("/sales-tax/pay")
def pay_sales_tax(data: SalesTaxPaymentRequest, db: Session = Depends(get_db)):
    """Record a sales tax payment — DR Sales Tax Payable, CR Bank Account"""
    from app.services.accounting import create_journal_entry, get_sales_tax_account_id
    from app.services.closing_date import check_closing_date

    pay_date = data.date or date.today()
    check_closing_date(db, pay_date)

    amount = _q(data.amount)
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")

    bank_account = (
        db.query(Account).filter(Account.id == data.pay_from_account_id).first()
    )
    if not bank_account:
        raise HTTPException(status_code=404, detail="Bank account not found")
    # Tax is paid out of a bank or card account. The picker used to offer
    # every asset (Accounts Receivable, Inventory, Undeposited Funds ...)
    # and the credit landed wherever the user pointed it.
    if not bank_account.bank_kind:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{bank_account.name} is not a bank or credit card account. "
                "Pick the bank or credit card account the tax was paid from."
            ),
        )

    tax_account_id = get_sales_tax_account_id(db)
    if not tax_account_id:
        raise HTTPException(
            status_code=400, detail="Sales Tax Payable account (2200) not found"
        )

    # The collection allowance (#1830): tax collected that the agency lets
    # the seller keep. It leaves Sales Tax Payable with the payment and is
    # income, so the payable is not left holding it.
    allowance = _q(data.collection_allowance or 0)
    if allowance < 0:
        raise HTTPException(
            status_code=400, detail="A collection allowance can't be negative"
        )
    allowance_account = None
    if allowance > 0:
        if not data.allowance_account_id:
            raise HTTPException(
                status_code=400,
                detail="Pick the income account the collection allowance goes to.",
            )
        allowance_account = (
            db.query(Account).filter(Account.id == data.allowance_account_id).first()
        )
        if not allowance_account:
            raise HTTPException(
                status_code=404, detail="Collection allowance account not found"
            )
        if allowance_account.account_type != AccountType.INCOME:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{allowance_account.name} is not an income account. A "
                    "collection allowance is income: pick an income or other "
                    "income account."
                ),
            )

    journal_lines = [
        {
            "account_id": tax_account_id,
            "debit": _q(amount + allowance),
            "credit": Decimal("0"),
            "description": "Sales tax payment",
        },
        {
            "account_id": bank_account.id,
            "debit": Decimal("0"),
            "credit": amount,
            "description": "Sales tax payment",
        },
    ]
    if allowance_account is not None:
        journal_lines.append(
            {
                "account_id": allowance_account.id,
                "debit": Decimal("0"),
                "credit": allowance,
                "description": "Sales tax collection allowance",
            }
        )

    reference = data.reference if data.reference is not None else data.check_number

    txn = create_journal_entry(
        db,
        pay_date,
        "Sales Tax Payment",
        journal_lines,
        source_type="sales_tax_payment",
        reference=reference,
    )
    db.commit()
    return {
        "status": "ok",
        "transaction_id": txn.id,
        "amount": float(amount),
        "collection_allowance": float(allowance),
    }


def ap_aging_report(db: Session, as_of_date: date) -> dict:
    """The A/P Aging report's figures, in home currency, netted of the credits
    a vendor holds for us (unapplied vendor credits and the part of a bill
    payment not yet applied to a bill), so the total equals account 2000 and
    each vendor's row equals the vendor balance. The analytics page and the
    assistant read these too, so no two views of payables disagree (found
    integrating the 2.17.3 exploratory fixes: the A/R side had been made to
    tie; this side still summed raw document-currency balances)."""
    from app.services.contact_balances import home_amount
    from app.services.open_balances import (
        open_bills_home_as_of,
        unapplied_bill_payments_as_of,
        unapplied_vendor_credits_as_of,
    )

    vendor_names = {v.id: v.name for v in db.query(Vendor.id, Vendor.name).all()}
    aging: dict = {}

    def row(vid):
        if vid not in aging:
            aging[vid] = {
                "vendor_name": vendor_names.get(vid, "Unknown"),
                "vendor_id": vid,
                "current": Decimal(0),
                "over_30": Decimal(0),
                "over_60": Decimal(0),
                "over_90": Decimal(0),
                "total": Decimal(0),
                "unapplied_credits": Decimal(0),
            }
        return aging[vid]

    # What was open on the date, not what is open today: a bill paid since
    # still counts, so the total is account 2000 on that date, as the A/R
    # side does. Only bills dated on or before it (#285).
    paid_over = []
    # At the rate each was booked at, as the ledger carries it.
    for bill, _open_amount, bal in open_bills_home_as_of(db, as_of_date):
        if bal < 0:
            paid_over.append((bill.vendor_id, -bal))
            continue
        r = row(bill.vendor_id)
        # A bill with no due date (bills made from a PO before 2.18
        # never got one) ages from its date and terms, not as current.
        # by the bill's own rule (#664): its term if it was saved under one,
        # else the old reading of its text, never a term added since
        due = bill.due_date or document_due_date(db, bill)
        days = (as_of_date - due).days
        if days <= 0:
            r["current"] += bal
        elif days <= 30:
            r["over_30"] += bal
        elif days <= 60:
            r["over_60"] += bal
        else:
            r["over_90"] += bal
        r["total"] += bal

    def credit(vid, amount):
        # A credit has no due date, so it reduces the newest bucket — it is
        # money available now, not money aged — and shows on its own line,
        # because "you owe 700" and "you owe 1,000 and hold a 300 credit" are
        # different facts to a person about to pay a vendor (issue #129).
        r = row(vid)
        r["unapplied_credits"] += amount
        r["current"] -= amount
        r["total"] -= amount

    # a bill paid for more than it came to: the vendor holds the difference
    for vid, amount in paid_over:
        credit(vid, amount)

    for vc, left in unapplied_vendor_credits_as_of(db, as_of_date):
        credit(vc.vendor_id, _q(left))

    for bp, left in unapplied_bill_payments_as_of(db, as_of_date):
        credit(bp.vendor_id, home_amount(left, bp.exchange_rate))

    # A journal entry on A/P that names the vendor (#897): QuickBooks keeps it
    # as the vendor's payable and an import carries it. The vendor's entries
    # that lower what is owed pay its oldest raising ones first (#917), so
    # what is still owed ages from the entry it is owed on, and only a
    # payment with nothing left to pay is a credit, as a vendor credit is.
    from app.services.control_journal_lines import aging_bucket, applied, payable_lines

    for vid, aged in applied(payable_lines(db, as_of_date, named_only=True)).items():
        for on, left in aged.open_items:
            r = row(vid)
            r[aging_bucket(as_of_date, on)] += left
            r["total"] += left
        if aged.credit:
            credit(vid, aged.credit)

    _COLS = ("current", "over_30", "over_60", "over_90", "total", "unapplied_credits")
    items = sorted(aging.values(), key=lambda i: (i["vendor_name"] or "").lower())
    totals = {"vendor_name": "TOTAL", "vendor_id": 0}
    for k in _COLS:
        totals[k] = float(sum((i[k] for i in items), Decimal(0)))
    for item in items:
        for k in _COLS:
            item[k] = float(item[k])
    return {"as_of_date": as_of_date.isoformat(), "items": items, "totals": totals}


@router.get("/ap-aging", dependencies=[Depends(refuse_unknown_filters)])
def ap_aging(as_of_date: date = Query(default=None), db: Session = Depends(get_db)):
    """AP Aging report — mirrors AR aging but for bills."""
    return ap_aging_report(db, as_of_date or date.today())


@router.get("/ap-aging/csv", dependencies=[Depends(refuse_unknown_filters)])
def ap_aging_csv_route(
    request: Request,
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """The A/P Aging as a spreadsheet (#393): the file the Accountant's
    Package carries, on its own. Always the whole company, as the screen
    is (opened from a vendor's page it only highlights their row)."""
    from app.routes.csv import _csv_response
    from app.routes.reports.financial import _company_name
    from app.services.ledger_exports import aging_csv

    data = ap_aging_report(db, as_of_date or date.today())
    name = f"ap-aging_{data['as_of_date']}"
    return _csv_response(
        aging_csv(data, _company_name(db), "ap"), f"{name}.csv", request
    )


@router.get("/ap-aging/pdf", dependencies=[Depends(refuse_unknown_filters)])
def ap_aging_pdf(as_of_date: date = Query(default=None), db: Session = Depends(get_db)):
    """The A/P Aging in the report PDF theme (#808): the as-of date, the
    buckets, a row per vendor and the totals, as the screen shows them.
    Always the whole company, as the screen and Save CSV are."""
    from app.routes.reports.financial import _pdf_response
    from app.services.ledger_exports import aging_section
    from app.services.terminology import terms_from_db

    data = ap_aging_report(db, as_of_date or date.today())
    return _pdf_response(
        [aging_section(data, "ap", terms_from_db(db))],
        db,
        f"ap-aging_{data['as_of_date']}.pdf",
    )


@router.get("/1099-summary")
def report_1099_summary(
    year: int = Query(
        default=None, ge=2000, le=2100, description="A tax year, 2000 to 2100"
    ),
    db: Session = Depends(get_db),
):
    """1099 Summary: total payments to 1099 vendors for a year. A threshold
    is for each person paid, so vendor records with the same tax ID, form and
    box are counted together toward it; `counted_together`, there only when
    some were, says which in a sentence each."""
    if not year:
        year = date.today().year

    from app.services.form_1099 import (
        _files_misc,
        all_1099_vendors,
        counted_together,
        misc_box,
        misc_box_title,
        misc_threshold,
        reporting,
        vendor_payment_totals,
    )

    # The same rule as the 1099-NEC / 1096, so a vendor on this summary is
    # on those forms too (NEC type).
    vendors_1099 = all_1099_vendors(db)
    if not vendors_1099:
        return {"year": year, "items": [], "total": 0, "vendors_above_threshold": 0}

    # The form's own total of what each vendor was paid (#1801): the year's
    # bill payments, voided ones (#287) and those paid from a card (#1756)
    # left out, plus the register entries that name the vendor (#590) and
    # the expenses entered for it (#1814). It is the payment that counts,
    # applied to a bill or not; this summary used to add up the amounts
    # applied, and so left a prepayment out.
    totals_by_vendor = vendor_payment_totals(db, year)

    from app.services.form_1099 import nec_threshold

    threshold = nec_threshold(year)  # $600 through 2025, $2,000 from 2026
    status = reporting(vendors_1099, totals_by_vendor, year)
    items = []
    total = Decimal(0)
    above_threshold = 0
    missing_w9 = 0  # reportable, and no W-9 on file (#257)

    for vendor in vendors_1099:
        vendor_total = Decimal(str(totals_by_vendor.get(vendor.id, 0) or 0))
        total += vendor_total
        if _files_misc(vendor):
            box = misc_box(vendor)
            row_threshold = misc_threshold(box, year)
            misc_box_value = box
            misc_box_title_value = misc_box_title(box)
            row_threshold_value = float(row_threshold)
        else:
            misc_box_value = None
            misc_box_title_value = None
            row_threshold_value = float(threshold)
        row_above_threshold = status[vendor.id]["reportable"]
        if row_above_threshold:
            above_threshold += 1
            if not vendor.w9_on_file:
                missing_w9 += 1

        items.append(
            {
                "vendor_id": vendor.id,
                "vendor_name": vendor.name,
                "tax_id": vendor.tax_id or "",
                "vendor_1099_type": vendor.vendor_1099_type or "NEC",
                "total_paid": float(vendor_total),
                "above_threshold": row_above_threshold,
                "w9_on_file": bool(vendor.w9_on_file),
                "vendor_1099_misc_box": misc_box_value,
                "vendor_1099_misc_box_title": misc_box_title_value,
                "threshold": row_threshold_value,
            }
        )

    items.sort(key=lambda x: x["total_paid"], reverse=True)
    together = counted_together(vendors_1099, totals_by_vendor, year)

    return {
        "year": year,
        "items": items,
        "total": float(total),
        **({"counted_together": together} if together else {}),
        "vendors_above_threshold": above_threshold,
        "vendors_missing_w9": missing_w9,
        "threshold": float(threshold),
    }
