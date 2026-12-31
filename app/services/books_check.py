# ============================================================================
# Books Check (#893) — do these books agree with themselves?
#
# A company file can balance to the cent while a subledger quietly disagrees
# with its control account: the A/R Aging against Accounts Receivable, the
# payments waiting to be deposited against Undeposited Funds, the inventory
# valuation against Inventory. The trial balance cannot see that (the ledger
# is internally consistent, it is just missing or carrying something); only
# tying each control account to its subledger can. This is that tie, one row
# per pair, as of a date, each with the documents behind a difference
# wherever they can be named.
#
# The subledger figures are the existing reports' own (the agings, the
# customer and vendor balances, the pending-deposit list, the inventory
# valuation, the Sales Tax report, the Retainage report), called here rather
# than computed another way, so the check and the report a bookkeeper opens
# next cannot disagree. Control accounts are resolved through
# app/services/control_accounts.py. Nothing is stored; every read computes.
#
# Every figure stored on a row (an invoice's balance, a bill's, a credit's,
# an account's, an item's count) is held to its one definition, the views of
# app/db_definitions.py (#1843), and each customer's statement to their
# balance.
#
# Accrual basis: the agings, the deposits and the payable figures are
# accrual figures. One row is about the cash basis, which the database
# works out from the documents (cash_ledger.py).
#
# THE RULE FOR A DOCUMENT DATED AFTER THE AS-OF DAY: every row reads both of
# its figures to the as-of day, so such a document is in neither. The list
# is rebuilt for that day from the documents dated on or before it and what
# was applied to them by then, and the account is read to the same day.
# W-242 was the one row that read one figure each way: a customer payment
# dated next week was on the Make Deposits list, which has no date, and not
# yet in Undeposited Funds as of today, and the row read "apart" on books
# that agreed. That row now takes the list as it stood on the as-of day
# (undeposited_funds.waiting_balance(as_of=...)) and says how much the
# Make Deposits page shows beyond it. The one exception is inventory: the
# quantity on hand and the average cost are kept for today only and cannot
# be rebuilt for a day, so its valuation and the ledger's Inventory are
# both read whole, as they always were.
# ============================================================================

from __future__ import annotations

import contextvars
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.bills import Bill, BillPayment, BillStatus
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.payroll import PayRun, PayRunStatus
from app.models.transactions import Transaction, TransactionLine
from app.models.vendor_credits import (
    VendorCredit,
    VendorCreditStatus,
)
from app.services import control_accounts
from app.services.accounting import _q

ZERO = Decimal("0")
# Documents named per row, at most: a converted file can hold thousands of
# journal entries on Accounts Receivable, and the row says how many more.
MAX_DOCUMENTS = 25

PASS = "pass"
DIFFERENCE = "difference"
NOT_CHECKED = "not_checked"


@dataclass
class Check:
    """One row of the Books Check: a subledger beside its control account."""

    key: str
    name: str
    subledger_label: str
    control_label: str
    subledger: Optional[Decimal]
    control: Optional[Decimal]
    difference: Optional[Decimal]
    # True agrees, False differs, None was not checked (the row says why)
    ok: Optional[bool]
    sentence: str
    documents: list[dict] = field(default_factory=list)
    more_documents: int = 0

    @property
    def status(self) -> str:
        if self.ok is None:
            return NOT_CHECKED
        return PASS if self.ok else DIFFERENCE

    def as_dict(self) -> dict:
        out = asdict(self)
        for k in ("subledger", "control", "difference"):
            out[k] = None if out[k] is None else float(out[k])
        out["status"] = self.status
        return out


# ── helpers ──────────────────────────────────────────────────────────────


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def _money(amount) -> str:
    amount = _q(_d(amount))
    return f"-${-amount:,.2f}" if amount < 0 else f"${amount:,.2f}"


# What a document behind a difference is called, in words (#928): the one
# table the JSON (`type_label`), the PDF and the CSV read, so the files a
# person takes away say what the window says ("Card charge", not "Cc
# charge"). The window keeps the company's own words for an invoice, a
# customer and a job (Terms) and reads this for the rest.
DOCUMENT_WORDS = {
    "invoice": "Invoice",
    "customer": "Customer",
    "job": "Job",
    "credit_memo": "Credit memo",
    "bill": "Bill",
    "bill_payment": "Bill payment",
    "payment": "Payment",
    "vendor_credit": "Vendor credit",
    "deposit": "Deposit",
    "journal": "Journal entry",
    "pay_run": "Pay run",
    "expense": "Expense",
    "cc_charge": "Card charge",
    "job_cost": "Job cost",
    "vendor": "Vendor",
    "item": "Item",
    "account": "Account",
}


def document_words(kind: str) -> str:
    words = DOCUMENT_WORDS.get(kind)
    if words:
        return words
    plain = str(kind or "").replace("_", " ")
    return plain[:1].upper() + plain[1:]


def _doc(kind: str, rid, number, amount, why: str) -> dict:
    return {
        "type": kind,
        "type_label": document_words(kind),
        "id": rid,
        "number": "" if number is None else str(number),
        "amount": None if amount is None else float(_q(_d(amount))),
        "why": why,
    }


def _cap(docs: list[dict]) -> tuple[list[dict], int]:
    return docs[:MAX_DOCUMENTS], max(len(docs) - MAX_DOCUMENTS, 0)


def _balance(
    db: Session, account_ids: Iterable[int], as_of: date, debit_normal: bool
) -> Decimal:
    """The accounts' ledger balance to `as_of`, in their natural direction:
    the figure the Balance Sheet prints for them."""
    ids = [i for i in account_ids if i is not None]
    if not ids:
        return ZERO
    dr, cr = (
        db.query(
            func.coalesce(func.sum(TransactionLine.debit), 0),
            func.coalesce(func.sum(TransactionLine.credit), 0),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id.in_(ids), Transaction.date <= as_of)
        .one()
    )
    return _q(_d(dr) - _d(cr) if debit_normal else _d(cr) - _d(dr))


def _account_words(db: Session, account_id: int) -> str:
    from app.services.account_label import label_for

    return label_for(db.get(Account, account_id), db)


def _txn_doc(txn: Transaction, amount, why: str) -> dict:
    """The document a journal transaction belongs to, as a link target: the
    invoice, bill or payment behind it where the transaction has one, else
    the entry itself."""
    st = txn.source_type or ""
    by_source = {
        "invoice": "invoice",
        "invoice_edit": "invoice",
        "bill": "bill",
        "bill_edit": "bill",
        "payment": "payment",
        "payment_refund": "payment",
        "payment_return": "payment",
        "bill_payment": "bill_payment",
        "credit_memo": "credit_memo",
        "credit_memo_refund": "credit_memo",
        "vendor_credit": "vendor_credit",
        "payroll": "pay_run",
        "job_cost": "job_cost",
        "job_cost_reversal": "job_cost",
    }
    by_txn = {"deposit": "deposit", "expense": "expense", "cc_charge": "cc_charge"}
    if st in by_source and txn.source_id:
        return _doc(by_source[st], txn.source_id, txn.reference or "", amount, why)
    if st in by_txn:
        return _doc(by_txn[st], txn.id, txn.reference or "", amount, why)
    return _doc("journal", txn.id, txn.reference or f"entry {txn.id}", amount, why)


def _row(
    key,
    name,
    sub_label,
    ctl_label,
    sub,
    ctl,
    pass_text,
    diff_text,
    docs_fn,
    t,
) -> Check:
    """A pair's row: PASS with `pass_text`, or the difference with
    `diff_text` (formatted with the figures) and the documents behind it."""
    sub, ctl = _q(sub), _q(ctl)
    diff = _q(sub - ctl)
    if diff == ZERO:
        return Check(
            key, name, sub_label, ctl_label, sub, ctl, diff, True, _words(t, pass_text)
        )
    docs, more = _cap(docs_fn() if docs_fn else [])
    # the distance between the two figures, unsigned: the sentence already
    # says which is bigger, and "-$80.00 apart" read as a typo (#926); the
    # Difference column and the JSON's `difference` keep the sign
    sentence = diff_text.format(
        sub=_money(sub), ctl=_money(ctl), diff=_money(abs(diff))
    )
    return Check(
        key,
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        diff,
        False,
        _words(t, sentence),
        [_doc_words(t, d) for d in docs],
        more,
    )


# The chart's account names as they stand while one Books Check runs
# (#944): the vocabulary pass must leave them as the chart has them. Set by
# books_check() for its own run and read by _words; a context variable, not
# a module list, so two checks at once (two sign-ins, the window and a CSV)
# never read each other's names or clear them mid-run (#951).
_chart_labels: contextvars.ContextVar[tuple[str, ...]] = contextvars.ContextVar(
    "books_check_chart_labels", default=()
)


def _words(t, text: str) -> str:
    """The company's own words for a sentence, with the article made to fit
    the word that replaced the key (#933): Terms swaps the noun and left "an
    invoice" as "an pledge". An account's name is the company's own word
    from its chart and is put back as the chart has it (#944: a nonprofit's
    2010 Accrued Job Costs read "Accrued Grant Costs")."""
    out = re.sub(r"\b([Aa])n (?=[^aeiouAEIOU\W])", r"\1 ", t.text(text))
    for label in _chart_labels.get():
        if label and label in text:
            swapped = t.text(label)
            if swapped != label and swapped in out:
                out = out.replace(swapped, label)
    return out


def _doc_words(t, doc: dict) -> dict:
    """A document's label and reason in the company's words, once, here,
    so the JSON, the window, the PDF and the CSV share one text (#933)."""
    return {
        **doc,
        "type_label": _words(t, doc.get("type_label") or ""),
        "why": _words(t, doc.get("why") or ""),
    }


def _not_checked(key, name, sub_label, ctl_label, sentence, t) -> Check:
    return Check(
        key, name, sub_label, ctl_label, None, None, None, None, _words(t, sentence)
    )


def _today_only(key, name, sub_label, ctl_label, what, as_of, t) -> Check:
    return _not_checked(
        key,
        name,
        sub_label,
        ctl_label,
        f"{what} is kept for today only, so it cannot be set beside the "
        f"ledger as of {as_of.isoformat()}. Run Books Check as of today to "
        "compare them.",
        t,
    )


# ── receivables ──────────────────────────────────────────────────────────


def _strays(db: Session, account_id: int, as_of: date, words: str, receivable: bool):
    """The entries on a control account that no document of its subledger
    made and that name no customer (A/R) or vendor (A/P): a hand journal
    entry, a job cost entry, an import's nameless journal line. One that
    names its customer or vendor is that party's item, read by the aging and
    the balances (services/control_journal_lines.py, #897). Amounts are the
    debit less the credit."""
    from app.services.control_journal_lines import payable_lines, receivable_lines

    if receivable:
        lines, party = receivable_lines(db, as_of), "customer"
        fix = "move it to an invoice or a credit memo"
    else:
        lines, party = payable_lines(db, as_of), "vendor"
        from app.services.accrued_job_costs import account_words

        # the accrual account as the chart names it now (#1454)
        fix = f"move it to a bill or to {account_words(db)}"
    # On a QuickBooks Online import given its A/R Aging Detail, the open
    # invoices and unapplied payments are carried as documents and the
    # Journal's A/R lines stay unnamed on purpose (#915): the documents are
    # the receivable, so those lines are not strays, and "move it to an
    # invoice" would count the balance twice (#919). The same for A/P once
    # #713 carries the open bills.
    from app.services.qbo_export_import import SOURCE_TYPE as QBO, has_carried_documents

    covered = receivable and has_carried_documents(db)
    out = []
    for c in lines:
        if c.party_id is not None:
            continue
        txn = c.transaction
        if covered and txn.source_type == QBO:
            continue
        out.append(
            _txn_doc(
                txn,
                c.amount if receivable else -c.amount,
                f"Posted straight to {words} by {_source_words(txn.source_type)} "
                f"that names no {party}, so no {party}'s balance carries it; {fix}.",
            )
        )
    return out


# What posted a stray entry, in words with its article (#922): the sentence
# is what a person reads to fix a difference, and the raw source type gave
# "by a iif import" and "by a manual". Anything not listed is a journal
# entry, which is what every one of them is underneath.
_SOURCE_WORDS = {
    "manual": "a journal entry",
    "iif_import": "an IIF import",
    "qb_ledger_import": "a QuickBooks Desktop import",
    "qbo_export_import": "a QuickBooks Online import",
    "xero_import": "a Xero import",
    "myob_import": "a MYOB import",
    "sage_import": "a Sage 50 import",
    "wave_import": "a Wave import",
    "zoho_import": "a Zoho Books import",
    "gnucash_import": "a GnuCash import",
    "opening_balance": "the opening balance entry",
    "bank_entry": "a register entry",
    "job_cost": "a job cost entry",
    "job_cost_reversal": "a job cost entry's reversal",
    "functional_allocation": "an allocation",
    "adjustment": "an inventory adjustment",
    "item_opening": "an item's opening count",
    "depreciation": "a depreciation entry",
    "asset_acquisition": "a fixed asset's acquisition",
    "asset_disposal": "a fixed asset's disposal",
    "transfer": "a transfer",
    "deposit": "a deposit",
    "check": "a check",
    "expense": "an expense",
    "cc_charge": "a credit card charge",
    "payroll": "a pay run",
    "pto": "a time-off accrual",
    "payment_refund": "a refund",
    "payment_return": "a returned check",
    "credit_memo_refund": "a refund",
    "sales_tax_payment": "a sales tax payment",
    "restriction_release": "a release from restriction",
    "in_kind_gift": "an in-kind gift",
    "job_deposit": "a job deposit",
    "commission_closing": "a deal's closing",
    "trust_receipt": "a deal's trust ledger",
    "trust_payment": "a deal's trust ledger",
    "trust_commission": "a deal's trust ledger",
    "trust_own_in": "the brokerage's own funds in trust",
    "trust_own_fee": "the brokerage's own funds in trust",
    "trust_own_out": "the brokerage's own funds in trust",
    "accountants_copy": "the accountant's changes",
}


def _source_words(source_type) -> str:
    base = (source_type or "manual").removesuffix("_void").removesuffix("_edit")
    return _SOURCE_WORDS.get(base, "a journal entry")


def check_ar_aging(db: Session, as_of: date, t) -> Check:
    """A/R Aging total = Accounts Receivable."""
    from app.routes.reports.receivables import ar_aging_report

    name, sub_label, ctl_label = (
        "A/R Aging = Accounts Receivable",
        "A/R Aging total",
        "Accounts Receivable",
    )
    ar_id = control_accounts.find(db, "1100")
    if ar_id is None:
        return _not_checked(
            "ar_aging",
            name,
            sub_label,
            ctl_label,
            "This chart has no Accounts Receivable account (1100), so there "
            "is nothing to set the A/R Aging beside.",
            t,
        )
    sub = _d(ar_aging_report(db, as_of)["totals"]["total"])
    ctl = _balance(db, [ar_id], as_of, True)
    words = _account_words(db, ar_id)
    return _row(
        "ar_aging",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The A/R Aging total equals {words} as of {as_of.isoformat()}.",
        "The A/R Aging total is {sub} and "
        + words
        + " is {ctl}, {diff} apart. Look at the documents below: an "
        "entry posted straight to the account (a journal entry, a job cost entry) "
        "that names no customer, which no customer's balance carries. "
        "The Journal checks further down name a voided document still posting "
        "and a posted invoice with no journal entry.",
        lambda: _strays(db, ar_id, as_of, words, True),
        t,
    )


def _routed_customer_balances(db: Session, as_of: date) -> dict[int, Decimal]:
    """Each customer's balance on the A/R Aging row it lands on: a
    sub-customer billed with its parent (#638) adds to the parent's. As of
    the check's date, so a future-dated invoice is neither side's yet
    (#930)."""
    from app.services.contact_balances import customer_balances
    from app.services.sub_customers import billed_with_parent

    routed = billed_with_parent(db)
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for cid, bal in customer_balances(db, as_of=as_of).items():
        out[routed.get(cid, cid)] += _d(bal)
    return dict(out)


def check_customer_balances(db: Session, as_of: date, today: date, t) -> Check:
    """The customers' balances add up to Accounts Receivable."""
    from app.routes.reports.receivables import ar_aging_report

    name, sub_label, ctl_label = (
        "Customer balances = Accounts Receivable",
        "Customer balances",
        "Accounts Receivable",
    )
    ar_id = control_accounts.find(db, "1100")
    if ar_id is None:
        return _not_checked(
            "customer_balances",
            name,
            sub_label,
            ctl_label,
            "This chart has no Accounts Receivable account (1100).",
            t,
        )
    if as_of != today:
        return _today_only(
            "customer_balances",
            name,
            sub_label,
            ctl_label,
            "A customer's balance",
            as_of,
            t,
        )
    balances = _routed_customer_balances(db, as_of)
    sub = sum(balances.values(), ZERO)
    ctl = _balance(db, [ar_id], as_of, True)
    words = _account_words(db, ar_id)

    def documents():
        from app.models.contacts import Customer

        rows = ar_aging_report(db, as_of)["items"]
        aged = {r["customer_id"]: _q(_d(r["total"])) for r in rows}
        # the party by name from its record (#930): a customer with no
        # aging row has a name all the same
        names = {cid: name for cid, name in db.query(Customer.id, Customer.name)}
        names.update({r["customer_id"]: r["customer_name"] for r in rows})
        out = []
        for cid in sorted(set(aged) | set(balances)):
            bal = _q(balances.get(cid, ZERO))
            if bal != aged.get(cid, ZERO):
                out.append(
                    _doc(
                        "customer",
                        cid,
                        names.get(cid, ""),
                        bal - aged.get(cid, ZERO),
                        f"The customer's balance is {_money(bal)}; their A/R "
                        f"Aging row is {_money(aged.get(cid, ZERO))}.",
                    )
                )
        return out + _strays(db, ar_id, as_of, words, True)

    return _row(
        "customer_balances",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The customers' balances add up to {words}.",
        "The customers' balances add up to {sub} and " + words + " is {ctl}, "
        "{diff} apart. Look at the documents below: a customer whose balance is "
        "not their A/R Aging row, or an "
        "entry posted straight to the account.",
        documents,
        t,
    )


# ── payables ─────────────────────────────────────────────────────────────


def _credit_side(docs: list[dict]) -> list[dict]:
    """Documents on a credit-normal account: the amount as the account
    carries it (a credit is positive)."""
    return [
        {**d, "amount": None if d["amount"] is None else -d["amount"]} for d in docs
    ]


def check_ap_aging(db: Session, as_of: date, t) -> Check:
    """A/P Aging total = Accounts Payable."""
    from app.routes.reports.payables_tax import ap_aging_report

    name, sub_label, ctl_label = (
        "A/P Aging = Accounts Payable",
        "A/P Aging total",
        "Accounts Payable",
    )
    ap_id = control_accounts.find(db, "2000")
    if ap_id is None:
        return _not_checked(
            "ap_aging",
            name,
            sub_label,
            ctl_label,
            "This chart has no Accounts Payable account (2000), so there is "
            "nothing to set the A/P Aging beside.",
            t,
        )
    sub = _d(ap_aging_report(db, as_of)["totals"]["total"])
    ctl = _balance(db, [ap_id], as_of, False)
    words = _account_words(db, ap_id)
    return _row(
        "ap_aging",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The A/P Aging total equals {words} as of {as_of.isoformat()}.",
        "The A/P Aging total is {sub} and "
        + words
        + " is {ctl}, {diff} apart. Look at the documents below: an "
        "entry posted straight to the account (a journal entry, a job cost entry) "
        "that names no vendor, which no vendor's balance carries. The "
        "Journal checks further down name a voided document still posting and "
        "a posted bill with no journal entry.",
        lambda: _credit_side(_strays(db, ap_id, as_of, words, False)),
        t,
    )


def check_vendor_balances(db: Session, as_of: date, today: date, t) -> Check:
    """The vendors' balances add up to Accounts Payable."""
    from app.routes.reports.payables_tax import ap_aging_report
    from app.services.contact_balances import vendor_balances

    name, sub_label, ctl_label = (
        "Vendor balances = Accounts Payable",
        "Vendor balances",
        "Accounts Payable",
    )
    ap_id = control_accounts.find(db, "2000")
    if ap_id is None:
        return _not_checked(
            "vendor_balances",
            name,
            sub_label,
            ctl_label,
            "This chart has no Accounts Payable account (2000).",
            t,
        )
    if as_of != today:
        return _today_only(
            "vendor_balances",
            name,
            sub_label,
            ctl_label,
            "A vendor's balance",
            as_of,
            t,
        )
    balances = {vid: _d(b) for vid, b in vendor_balances(db, as_of=as_of).items()}
    sub = sum(balances.values(), ZERO)
    ctl = _balance(db, [ap_id], as_of, False)
    words = _account_words(db, ap_id)

    def documents():
        rows = ap_aging_report(db, as_of)["items"]
        aged = {r["vendor_id"]: _q(_d(r["total"])) for r in rows}
        from app.models.contacts import Vendor

        names = {vid: name for vid, name in db.query(Vendor.id, Vendor.name)}
        names.update({r["vendor_id"]: r["vendor_name"] for r in rows})
        out = []
        for vid in sorted(set(aged) | set(balances)):
            bal = _q(balances.get(vid, ZERO))
            if bal != aged.get(vid, ZERO):
                out.append(
                    _doc(
                        "vendor",
                        vid,
                        names.get(vid, ""),
                        bal - aged.get(vid, ZERO),
                        f"The vendor's balance is {_money(bal)}; their A/P "
                        f"Aging row is {_money(aged.get(vid, ZERO))}.",
                    )
                )
        return out + _credit_side(_strays(db, ap_id, as_of, words, False))

    return _row(
        "vendor_balances",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The vendors' balances add up to {words}.",
        "The vendors' balances add up to {sub} and " + words + " is {ctl}, "
        "{diff} apart. Look at the documents below: a vendor whose balance is "
        "not their A/P Aging row, or an "
        "entry posted straight to the account.",
        documents,
        t,
    )


# ── accrued job costs ────────────────────────────────────────────────────

_ACCRUAL_SOURCES = (
    "job_cost",
    "job_cost_void",
    "job_cost_reversal",
    "job_cost_reversal_void",
)


def _accrual_strays(db: Session, acct_id: int, as_of: date) -> list[dict]:
    """Entries on 2010 that no job cost entry made (a hand journal entry, a
    bill line coded to it), credit-positive: what the open accruals cannot
    explain."""
    from app.services.voids import voided_transaction_ids

    # the account as the chart names it now (#1454)
    words = _account_words(db, acct_id)
    rows = (
        db.query(
            Transaction,
            func.coalesce(func.sum(TransactionLine.credit), 0)
            - func.coalesce(func.sum(TransactionLine.debit), 0),
        )
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id == acct_id, Transaction.date <= as_of)
        .group_by(Transaction.id)
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    rows = [
        (t, _q(_d(net)))
        for t, net in rows
        if (t.source_type or "") not in _ACCRUAL_SOURCES
        and not (t.source_type or "").endswith("_void")
        and _q(_d(net)) != ZERO
    ]
    voided = voided_transaction_ids(db, [t.id for t, _ in rows])
    return [
        _txn_doc(
            t,
            net,
            f"Posted to {words} by something other than a job cost entry, so "
            "no accrual reverses it.",
        )
        for t, net in rows
        if t.id not in voided
    ]


def _accrued_name(db: Session, acct_id: int) -> str:
    """2010's name as the chart has it now, without its number, as the other
    rows name their account ("Accrued Job Costs", "Accrued Grant Costs" on a
    nonprofit, or whatever it was renamed to: #1454, #1488)."""
    acct = db.get(Account, acct_id)
    name = str(acct.name or "").strip() if acct is not None else ""
    return name or "Accrued Job Costs"


def check_accrued_job_costs(db: Session, as_of: date, t) -> Optional[Check]:
    """Open accruals (job cost entries crediting 2010 not yet reversed) =
    2010 Accrued Job Costs (#897). No row for a chart without 2010: nothing
    was ever accrued there."""
    from app.services.accrued_job_costs import account_id, open_accruals

    acct_id = account_id(db)
    if acct_id is None:
        return None
    accruals = open_accruals(db, as_of)
    sub = sum((amount for _, amount in accruals), ZERO)
    ctl = _balance(db, [acct_id], as_of, False)
    words = _account_words(db, acct_id)
    # the row is titled with the account as the chart names it, as its
    # sentence is (#1488: a renamed 2010 kept "Accrued Job Costs" there)
    name = _accrued_name(db, acct_id)

    def documents():
        out = []
        for jc, amount in accruals:
            when = (
                f"reverses on {jc.reverses_on.isoformat()}"
                if jc.reverses_on
                else "has no reversal date"
            )
            out.append(
                _doc(
                    "job_cost",
                    jc.id,
                    jc.number,
                    amount,
                    f"Accrued on {jc.date.isoformat()} and not reversed yet; it "
                    f"{when}.",
                )
            )
        return out + _accrual_strays(db, acct_id, as_of)

    return _row(
        "accrued_job_costs",
        f"Open accruals = {name}",
        "Open accruals",
        name,
        sub,
        ctl,
        f"The open accrued job costs add up to {words} as of {as_of.isoformat()}.",
        "The open accrued job costs add up to {sub} and " + words + " is {ctl}, "
        "{diff} apart. Look at the entries below: each accrual still open, and "
        "anything posted to the account that is not a job cost entry, which "
        "no accrual reverses.",
        documents,
        t,
    )


# ── Undeposited Funds ────────────────────────────────────────────────────


def check_undeposited_funds(db: Session, as_of: date, today: date, t) -> Check:
    """Payments waiting to be deposited (the Make Deposits list) =
    Undeposited Funds."""
    from app.services.undeposited_funds import (
        customer_money_sources,
        dead_transaction_ids,
        uf_account_id,
        waiting_balance,
    )

    name, sub_label, ctl_label = (
        "Payments to deposit = Undeposited Funds",
        "Waiting to be deposited",
        "Undeposited Funds",
    )
    uf_id = uf_account_id(db)
    if uf_id is None:
        return _not_checked(
            "undeposited_funds",
            name,
            sub_label,
            ctl_label,
            "This chart has no Undeposited Funds account (1200), so no "
            "payment waits for a deposit.",
            t,
        )
    if as_of != today:
        return _today_only(
            "undeposited_funds",
            name,
            sub_label,
            ctl_label,
            "The list of payments waiting to be deposited",
            as_of,
            t,
        )
    # Both figures to the as-of day (W-242): what was waiting at the end of
    # it, beside the account read to it. A payment dated later is on the
    # Make Deposits list already and in neither figure here, so the row
    # says how much of that list it leaves out.
    sub = waiting_balance(db, uf_id, as_of)
    ctl = _balance(db, [uf_id], as_of, True)
    words = _account_words(db, uf_id)
    # What the dated cut left out is the list's own arithmetic: the Make
    # Deposits total less this row's figure, so the two always add up to
    # what that page shows.
    later = waiting_balance(db, uf_id) - sub
    not_counting = (
        f", not counting {_money(later)} dated after today" if later > ZERO else ""
    )

    def documents():
        # A line on 1200 that is not customer money and not a deposit: a
        # bill, expense or card charge saved on it before #785, which the
        # deposit list never offers (#821).
        money = customer_money_sources() | {"deposit"}
        rows = (
            db.query(TransactionLine, Transaction)
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id == uf_id)
            .order_by(Transaction.date, Transaction.id)
            .all()
        )
        dead = dead_transaction_ids(db, (txn for _, txn in rows))
        out = []
        for ln, txn in rows:
            st = txn.source_type or ""
            if txn.id in dead or st in money or st.endswith("_void"):
                continue
            out.append(
                _txn_doc(
                    txn,
                    _d(ln.debit) - _d(ln.credit),
                    f"Posted to {words} by a document that is not a customer's "
                    "payment, so it is never offered for deposit. Move it to "
                    "the account it belongs on.",
                )
            )
        return out

    return _row(
        "undeposited_funds",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The payments waiting to be deposited add up to {words}{not_counting}.",
        "The payments waiting to be deposited add up to {sub} and "
        + words
        + " is {ctl}"
        + not_counting
        + ", {diff} apart. Look at the lines below, posted to the "
        "account by something other than a customer's payment, and at a "
        "deposit entered by hand that took more than was waiting.",
        documents,
        t,
    )


# ── Inventory ────────────────────────────────────────────────────────────


def check_inventory(db: Session, as_of: date, today: date, t) -> Check:
    """Inventory valuation (every tracked item's quantity × average cost) =
    the ledger's Inventory, the figures the valuation report shows."""
    from app.models.items import InventoryMovement, Item
    from app.services.inventory_service import (
        current_valuation,
        get_inventory_asset_account_id,
    )

    name, sub_label, ctl_label = (
        "Inventory valuation = Inventory",
        "Inventory valuation",
        "Inventory",
    )
    if as_of != today:
        return _today_only(
            "inventory",
            name,
            sub_label,
            ctl_label,
            "The inventory valuation (quantity on hand × average cost)",
            as_of,
            t,
        )
    val = current_valuation(db)
    if val["ledger_balance"] is None:
        return _not_checked(
            "inventory",
            name,
            sub_label,
            ctl_label,
            "This chart has no Inventory account (1300) and no item carries "
            "one of its own, so there is no inventory to tie.",
            t,
        )
    sub, ctl = _d(val["total_value"]), _d(val["ledger_balance"])

    def documents():
        out = []
        tracked = db.query(Item).filter(Item.track_inventory.is_(True)).all()
        for item in tracked:
            last = (
                db.query(InventoryMovement)
                .filter(InventoryMovement.item_id == item.id)
                .order_by(InventoryMovement.id.desc())
                .first()
            )
            qty, avg = _d(item.quantity_on_hand), _d(item.avg_cost)
            # an inactive item with stock is in the valuation (#1804), so it
            # is no difference to explain
            if last is not None and (
                _d(last.balance_qty) != qty or _d(last.balance_avg_cost) != avg
            ):
                moved = _d(last.balance_qty) * _d(last.balance_avg_cost)
                out.append(
                    _doc(
                        "item",
                        item.id,
                        item.name,
                        qty * avg - moved,
                        f"Its quantity × average cost is {_money(qty * avg)}; "
                        f"its movements leave {_money(moved)}.",
                    )
                )
        # Postings on an inventory account that moved no item.
        accounts = {get_inventory_asset_account_id(db, it) for it in tracked}
        inv = control_accounts.find(db, "1300")
        accounts.add(inv)
        accounts.discard(None)
        moved_txns = {
            tid
            for (tid,) in db.query(InventoryMovement.transaction_id).filter(
                InventoryMovement.transaction_id.isnot(None)
            )
        }
        moved_sources = {
            (st, sid)
            for st, sid in db.query(
                InventoryMovement.source_type, InventoryMovement.source_id
            ).filter(InventoryMovement.source_id.isnot(None))
        }
        rows = (
            db.query(
                Transaction,
                func.sum(TransactionLine.debit) - func.sum(TransactionLine.credit),
            )
            .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id.in_(accounts))
            .group_by(Transaction.id)
            .order_by(Transaction.date, Transaction.id)
            .all()
        )
        # A voided entry and its reversal cancel, so neither is a difference
        # to explain (#1957). What reversals took out of each entry they
        # name: an entry reversed more than once is still off, by the rest.
        from app.services.voids import TRANSACTION_KEYED_VOIDS, voided_transaction_ids

        voided = voided_transaction_ids(db, [txn.id for txn, _ in rows])
        taken_back: dict[int, Decimal] = {}
        for txn, net in rows:
            if txn.source_type in TRANSACTION_KEYED_VOIDS and txn.source_id:
                taken_back[txn.source_id] = taken_back.get(txn.source_id, ZERO) + _d(
                    net
                )
        for txn, net in rows:
            st = txn.source_type or ""
            base = st[: -len("_void")] if st.endswith("_void") else st
            if txn.id in moved_txns or (base, txn.source_id) in moved_sources:
                continue
            if st.endswith("_void") or _q(_d(net)) == ZERO:
                continue
            if txn.id in voided:
                left = _q(_d(net) + taken_back.get(txn.id, -_d(net)))
                if left == ZERO:
                    continue
                out.append(
                    _txn_doc(
                        txn,
                        left,
                        "Voided more than once, so its reversing entries took "
                        "out more than it posted. A journal entry for this "
                        "amount puts the inventory account back.",
                    )
                )
                continue
            out.append(
                _txn_doc(
                    txn,
                    net,
                    "Posted to an inventory account without moving any item, "
                    "so the ledger changed and the valuation did not.",
                )
            )
        return out

    return _row(
        "inventory",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        "The inventory valuation equals the ledger's Inventory.",
        "The inventory valuation is {sub} and the ledger's Inventory is {ctl}, "
        "{diff} apart. Look at the items and postings below: an item whose "
        "count or average cost drifted from its movements, an inactive item "
        "still holding stock, or a posting to an inventory account that moved "
        "no item.",
        documents,
        t,
    )


# ── Payroll liabilities ──────────────────────────────────────────────────

_PAYROLL_SOURCES = ("payroll", "payroll_void")
# What a pay stub owes someone other than the employee: the withholdings,
# the employer's shares and the deductions process_pay_run credits to the
# payables (2310–2370 and the benefit codes' own liability accounts).
_STUB_LIABILITY_FIELDS = (
    "federal_tax",
    "state_tax",
    "ss_tax",
    "employer_ss_tax",
    "medicare_tax",
    "employer_medicare_tax",
    "futa_tax",
    "suta_tax",
    "state_other_employee",
    "state_other_employer",
    "pretax_deductions",
    "posttax_deductions",
    "garnishments",
)


def run_liabilities(run: PayRun) -> Decimal:
    """What a processed run's stubs say it owes to the agencies and the
    benefit providers: every withholding and employer share (the payables
    process_pay_run posts, by the same stub fields), plus the employer's
    benefit contributions (benefits_engine.gl_groups, which the posting
    reads too). Net pay is not here; a run whose net pay is held on a
    liability adds it separately."""
    from app.services.benefits_engine import gl_groups

    total = sum(
        (_d(getattr(s, f)) for s in run.stubs for f in _STUB_LIABILITY_FIELDS), ZERO
    )
    return _q(total + gl_groups(run).employer_total)


def _payroll_liability_accounts(db: Session) -> list[int]:
    """The liability accounts payroll owes from: every liability a pay run's
    entry ever credited, the payables the Payroll Accounts settings post to
    (their seeded defaults when none is chosen), the accounts chosen for
    the state items (#1731), and 2300 Payroll Liabilities with every
    liability under it. Bank and card accounts never."""
    from app.services.payroll_accounts import PIECES, default_account, posting_accounts
    from app.services.payroll_accounts import PayrollAccountProblem
    from app.services.payroll_accounts import chosen_state_items

    ids: set[int] = set()
    ids |= {
        aid
        for (aid,) in db.query(TransactionLine.account_id)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(Transaction.source_type == "payroll", TransactionLine.credit > 0)
        .distinct()
    }
    try:
        ids |= {v for v in posting_accounts(db).values() if v}
    except PayrollAccountProblem:
        for piece in PIECES:
            acct = default_account(db, piece)
            if acct is not None:
                ids.add(acct.id)
    ids |= set(chosen_state_items(db).values())
    # the umbrella the seeded liability pieces sit under (2300 Payroll
    # Liabilities), read from the pieces themselves rather than by number
    umbrellas = {
        n for piece in PIECES if "liability" in piece.kinds for n in piece.numbers[1:]
    }
    found = [
        a.id for a in db.query(Account).filter(Account.account_number.in_(umbrellas))
    ]
    umbrella_ids = set(found)
    # and every account under the umbrella, at any depth: a converted file's
    # payroll payables often sit in sub-accounts of their own. An account
    # the PTO accruals post to is left out: they accrue it, not a pay run.
    pto_ids = {
        aid
        for (aid,) in db.query(TransactionLine.account_id)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(Transaction.source_type == "pto")
        .distinct()
    }
    children: dict[int, list[int]] = defaultdict(list)
    for aid, parent in db.query(Account.id, Account.parent_id).filter(
        Account.parent_id.isnot(None)
    ):
        children[parent].append(aid)
    seen: set[int] = set()
    while found:
        aid = found.pop()
        if aid in seen:
            continue
        seen.add(aid)
        if aid in umbrella_ids or aid not in pto_ids:
            ids.add(aid)
        found.extend(children.get(aid, ()))
    if not ids:
        return []
    return [
        a.id
        for a in db.query(Account).filter(Account.id.in_(ids))
        if a.account_type == AccountType.LIABILITY and not a.bank_kind
    ]


def check_payroll_liabilities(db: Session, as_of: date, t) -> Check:
    """Unpaid payroll liabilities = Payroll Liabilities.

    The app keeps no list of tax deposits against pay runs, so "unpaid" is
    what processed runs accrued on their stubs (dated to `as_of`), plus an
    opening balance entered or imported for the accounts, less what was paid out of the
    accounts since (a check, expense, bill payment or journal entry
    debiting them). The difference is then a run whose entry does not post
    what its stubs say, or something else that credited the accounts."""
    from app.services.voids import voided_transaction_ids

    name, sub_label, ctl_label = (
        "Unpaid payroll liabilities = Payroll Liabilities",
        "Unpaid payroll liabilities",
        "Payroll liability accounts",
    )
    ids = _payroll_liability_accounts(db)
    if not ids:
        return _not_checked(
            "payroll_liabilities",
            name,
            sub_label,
            ctl_label,
            "This chart has no payroll liability account (2300 Payroll "
            "Liabilities or the payables under it), and no pay run has posted.",
            t,
        )
    ctl = _balance(db, ids, as_of, False)

    runs = (
        db.query(PayRun)
        .filter(PayRun.status == PayRunStatus.PROCESSED, PayRun.pay_date <= as_of)
        .order_by(PayRun.pay_date, PayRun.id)
        .all()
    )
    posted_by_txn = dict(
        db.query(
            TransactionLine.transaction_id,
            func.sum(TransactionLine.credit) - func.sum(TransactionLine.debit),
        )
        .filter(
            TransactionLine.account_id.in_(ids),
            TransactionLine.transaction_id.in_(
                [r.transaction_id for r in runs if r.transaction_id]
            ),
        )
        .group_by(TransactionLine.transaction_id)
        .all()
    )
    net_held = dict(
        db.query(TransactionLine.transaction_id, func.sum(TransactionLine.credit))
        .filter(
            TransactionLine.account_id.in_(ids),
            TransactionLine.description == "Net payroll",
            TransactionLine.transaction_id.in_(
                [r.transaction_id for r in runs if r.transaction_id]
            ),
        )
        .group_by(TransactionLine.transaction_id)
        .all()
    )
    accrued = ZERO
    run_docs = []
    for run in runs:
        owed = run_liabilities(run) + _q(_d(net_held.get(run.transaction_id)))
        accrued += owed
        posted = _q(_d(posted_by_txn.get(run.transaction_id)))
        label = run.pay_date.isoformat()  # the number; "Pay run" is its type (#932)
        if not run.transaction_id:
            run_docs.append(
                _doc(
                    "pay_run",
                    run.id,
                    label,
                    owed,
                    "Processed with no journal entry: its stubs owe "
                    f"{_money(owed)} that the ledger never received.",
                )
            )
        elif posted != owed:
            run_docs.append(
                _doc(
                    "pay_run",
                    run.id,
                    label,
                    posted - owed,
                    f"Its stubs owe {_money(owed)} to the agencies and "
                    f"providers; its entry credited the payroll liability "
                    f"accounts {_money(posted)}.",
                )
            )

    # Everything else that moved the accounts, transaction by transaction:
    # a net debit is a payment (out of the subledger), a net credit is
    # something no pay run accrued (named), unless it is an opening balance.
    other = (
        db.query(
            Transaction,
            func.sum(TransactionLine.credit) - func.sum(TransactionLine.debit),
        )
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .filter(
            TransactionLine.account_id.in_(ids),
            Transaction.date <= as_of,
            or_(
                Transaction.source_type.is_(None),
                Transaction.source_type.notin_(_PAYROLL_SOURCES),
            ),
        )
        .group_by(Transaction.id)
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    voided = voided_transaction_ids(db, [txn.id for txn, _ in other])
    # A balance brought in rather than accrued here: the Opening Balances
    # page's entry, or an import's journal (QuickBooks, IIF, Migrate Data),
    # which carried a converted file's unpaid withholdings with no pay run.
    from app.routes.journal import _journal_sources

    brought_in = {"opening_balance", *_journal_sources()} - {"manual"}
    paid = ZERO
    opening = ZERO
    other_docs = []
    for txn, net in other:
        net = _q(_d(net))
        st = txn.source_type or ""
        if net == ZERO or txn.id in voided or st.endswith("_void"):
            continue
        if net < 0:
            paid += -net
        elif st in brought_in:
            opening += net
        else:
            other_docs.append(
                _txn_doc(
                    txn,
                    net,
                    "Credited a payroll liability account outside a pay run, "
                    "so no stub explains it.",
                )
            )
    sub = _q(accrued + opening - paid)
    return _row(
        "payroll_liabilities",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        "What the processed pay runs still owe the agencies and providers "
        "equals the payroll liability accounts.",
        "What the processed pay runs still owe is {sub} and the payroll "
        "liability accounts hold {ctl}, {diff} apart. Look at the pay runs and "
        "entries below: a run whose entry does not post what its stubs say, or "
        "a journal entry that credited the accounts outside a pay run.",
        lambda: run_docs + other_docs,
        t,
    )


# ── Sales tax ────────────────────────────────────────────────────────────

_SALES_TAX_DOCS = {
    "invoice": "invoice",
    "invoice_edit": "invoice",
    "credit_memo": "credit_memo",
}


def check_sales_tax(db: Session, as_of: date, t) -> Check:
    """Sales tax collected less sales tax paid = Sales Tax Payable, where
    the chart has the account: the Sales Tax report's total tax (every
    invoice and credit memo dated to `as_of`) less the payments its
    ledger check finds and any collection allowance kept, beside the
    account's balance."""
    from app.routes.reports.payables_tax import sales_tax_report

    name, sub_label, ctl_label = (
        "Sales tax collected less paid = Sales Tax Payable",
        "Collected less paid",
        "Sales Tax Payable",
    )
    tax_id = control_accounts.find(db, "2200")
    if tax_id is None:
        return _not_checked(
            "sales_tax",
            name,
            sub_label,
            ctl_label,
            "This chart has no Sales Tax Payable account (2200), so there is "
            "nothing to tie the tax collected to.",
            t,
        )
    first = db.query(func.min(Transaction.date)).scalar()
    docs_first = min(
        [
            d
            for d in (
                first,
                db.query(func.min(Invoice.date))
                .filter(Invoice.status != InvoiceStatus.DRAFT)
                .scalar(),
                db.query(func.min(CreditMemo.date)).scalar(),
            )
            if d is not None
        ]
        or [as_of]
    )
    start = min(docs_first, as_of)
    data = sales_tax_report(start, as_of, "accrual", db)
    ledger = data["ledger"] or {}
    # A payment clears what was sent and the collection allowance kept
    # (#1830) from the account together; the report tells the two apart,
    # and both are tax that is no longer owed.
    kept = _q(_d(ledger.get("collection_allowance")))
    sub = _d(data["total_tax"]) - _d(ledger.get("payments")) - kept
    ctl = _d(ledger.get("balance"))
    words = _account_words(db, tax_id)
    # only books that kept an allowance read differently
    paid = "the tax paid and the collection allowance kept" if kept else "the tax paid"

    def documents():
        # each document's tax beside what its own entries put on 2200
        on_2200 = (
            db.query(
                Transaction,
                func.sum(TransactionLine.credit) - func.sum(TransactionLine.debit),
            )
            .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id == tax_id, Transaction.date <= as_of)
            .group_by(Transaction.id)
            .all()
        )
        by_doc: dict[tuple, Decimal] = defaultdict(lambda: ZERO)
        others = []
        inv_txn = {
            tid: iid
            for iid, tid in db.query(Invoice.id, Invoice.transaction_id).filter(
                Invoice.transaction_id.isnot(None)
            )
        }
        cm_txn = {
            tid: cid
            for cid, tid in db.query(CreditMemo.id, CreditMemo.transaction_id).filter(
                CreditMemo.transaction_id.isnot(None)
            )
        }
        for txn, net in on_2200:
            st = txn.source_type or ""
            if txn.id in inv_txn:
                by_doc[("invoice", inv_txn[txn.id])] += _d(net)
            elif txn.id in cm_txn:
                by_doc[("credit_memo", cm_txn[txn.id])] -= _d(net)
            elif st in _SALES_TAX_DOCS and txn.source_id:
                kind = _SALES_TAX_DOCS[st]
                sign = 1 if kind == "invoice" else -1
                by_doc[(kind, txn.source_id)] += sign * _d(net)
            elif st.endswith("_void") or st == "sales_tax_payment":
                continue
            elif _q(_d(net)) != ZERO:
                others.append(
                    _txn_doc(
                        txn,
                        net,
                        f"Posted to {words} by something other than an invoice, "
                        "a credit memo or a sales tax payment, so the Sales Tax "
                        "report does not count it.",
                    )
                )
        out = []
        # number -> id in two queries, not one lookup per report item
        # (the numbers are unique, so this matches the old .first()).
        invoice_ids = {
            num: iid for iid, num in db.query(Invoice.id, Invoice.invoice_number)
        }
        memo_ids = {
            num: cid for cid, num in db.query(CreditMemo.id, CreditMemo.memo_number)
        }
        for item in data["items"]:
            kind = item["type"]
            doc_id = (invoice_ids if kind == "invoice" else memo_ids).get(
                item["number"]
            )
            if doc_id is None:
                continue
            tax = abs(_q(_d(item["tax_amount"])))
            posted = _q(by_doc.get((kind, doc_id), ZERO))
            if tax != posted:
                out.append(
                    _doc(
                        kind,
                        doc_id,
                        item["number"],
                        tax - posted,
                        f"It charges {_money(tax)} of tax; its entries put "
                        f"{_money(posted)} on {words}.",
                    )
                )
        return out + others

    return _row(
        "sales_tax",
        name,
        sub_label,
        ctl_label,
        sub,
        ctl,
        f"The sales tax charged less {paid} equals {words}.",
        f"The sales tax charged less {paid} is "
        "{sub} and "
        + words
        + " is {ctl}, {diff} apart. Look at the documents below: an invoice "
        "or credit memo whose tax is not what its entry posted, or something "
        "else posted to the account (tax on a purchase from before 2.18, a "
        "journal entry). The Sales Tax report shows the same check by period.",
        documents,
        t,
    )


# ── Retainage (construction) ─────────────────────────────────────────────


def _retainage_rows(db: Session, as_of: date, t) -> list[Check]:
    """Construction mode: retainage held on pay applications = Retainage
    Receivable; retainage held from subcontractors = Retainage Payable. The
    Retainage report's document rows are the subledger; the ledger amount
    no document explains is its "Journal entries and other" row, which
    names the job."""
    from app.services.retainage_report import (
        PAYABLE_ACCOUNT,
        RECEIVABLE_ACCOUNT,
        retainage_account,
        retainage_report,
    )

    data = retainage_report(db, as_of)
    out = []
    for side, account_name, key, name, sub_label, held_by in (
        (
            "receivable",
            RECEIVABLE_ACCOUNT,
            "retainage_receivable",
            "Retainage on pay applications = Retainage Receivable",
            "Held by owners",
            "pay applications",
        ),
        (
            "payable",
            PAYABLE_ACCOUNT,
            "retainage_payable",
            "Retainage held from subs = Retainage Payable",
            "Held from subs",
            "subcontractors' bills",
        ),
    ):
        acct = retainage_account(db, account_name)
        if acct is None:
            out.append(
                _not_checked(
                    key,
                    name,
                    sub_label,
                    account_name,
                    f"This chart has no {account_name} account yet (Settings → "
                    "Company Type sets up the construction accounts).",
                    t,
                )
            )
            continue
        rows = data[side]["rows"]
        sub = sum(
            (_d(r["outstanding"]) for r in rows if r.get("kind") != "other"), ZERO
        )
        ctl = _d(data["books"][side])
        words = _account_words(db, acct.id)

        def documents(rows=rows, words=words):
            return [
                _doc(
                    "job",
                    r["job_id"],
                    r["job_name"],
                    r["outstanding"],
                    f"{words} holds this on the job with no pay application or "
                    "bill behind it: a journal entry posted straight to the "
                    "account, or a bill split across jobs.",
                )
                for r in rows
                if r.get("kind") == "other"
            ]

        out.append(
            _row(
                key,
                name,
                sub_label,
                account_name,
                sub,
                ctl,
                f"The retainage on the {held_by} equals {words}.",
                "The retainage on the "
                + held_by
                + " is {sub} and "
                + words
                + " is {ctl}, {diff} apart. Look at the jobs below, and at the "
                "Retainage report's Journal entries and other rows.",
                documents,
                t,
            )
        )
    return out


# ── The accounts the app posts to on its own (#1432) ─────────────────────

_TYPE_WORDS = {
    AccountType.ASSET: "an asset account",
    AccountType.LIABILITY: "a liability account",
    AccountType.EQUITY: "an equity account",
    AccountType.INCOME: "an income account",
    AccountType.COGS: "a cost of goods sold account",
    AccountType.EXPENSE: "an expense account",
}
_DEBIT_NORMAL = (AccountType.ASSET, AccountType.EXPENSE, AccountType.COGS)


def _split_balances(db: Session, splits, as_of: date) -> dict[int, Decimal]:
    """{older account id: its balance to `as_of`, in its natural direction}
    on the basis its role is posted on (the unapplied accounts hold cash
    lines only): one grouped query for every split."""
    from app.models.transactions import (
        LEDGER_BASIS_OPTION,
        READ_ACCRUAL,
        READ_CASH,
    )
    from app.services import system_accounts

    ids = {s.older.id for s in splits}
    if not ids:
        return {}
    balances = {}
    for reading in (READ_ACCRUAL, READ_CASH):
        rows = (
            db.query(
                TransactionLine.account_id,
                func.coalesce(func.sum(TransactionLine.debit), 0),
                func.coalesce(func.sum(TransactionLine.credit), 0),
            )
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(TransactionLine.account_id.in_(ids), Transaction.date <= as_of)
            .group_by(TransactionLine.account_id)
            .execution_options(**{LEDGER_BASIS_OPTION: reading})
        )
        balances[reading] = {i: _d(dr) - _d(cr) for i, dr, cr in rows}
    out: dict[int, Decimal] = {}
    for s in splits:
        cash = system_accounts.EVIDENCE[s.role].cash_unlinked
        net = balances[READ_CASH if cash else READ_ACCRUAL].get(s.older.id, ZERO)
        out[s.older.id] = _q(net if s.older.account_type in _DEBIT_NORMAL else -net)
    return out


def check_system_accounts(db: Session, as_of: date, t) -> Optional[Check]:
    """A note, only when there is something to say (#1432): an account the
    app posts to on its own that an older version split in two (renamed,
    then a second one made under the old name and posted to since), or one
    of a type its postings cannot have. Nothing is merged, moved or
    re-posted, and nothing is blocked; the row says what is there and what
    the person can do. No row when the chart has neither."""
    from app.services import system_accounts

    splits, wrong = system_accounts.findings(db, as_of)
    if not splits and not wrong:
        return None
    specs = system_accounts.roles()
    balances = _split_balances(db, splits, as_of)
    parts = []
    for s in splits:
        words = system_accounts.EVIDENCE[s.role].words
        older, current = _account_words(db, s.older.id), _account_words(
            db, s.current.id
        )
        parts.append(
            f"{older} and {current} both hold {words}: {older} held them "
            "until it was renamed in an earlier version, which then made "
            f"{current} under the old name and has posted there since. "
            f"{older} holds {_money(balances[s.older.id])} of them as of "
            f"{as_of.isoformat()}. The financial statements show both, but "
            f"what the app reads for {words} is {current} alone."
        )
    if splits:
        parts.append(
            "Nothing has been moved or merged. To bring them together, enter "
            "a journal entry (Journal Entries) that moves the older "
            "account's balance to the one the app posts to; there is no step "
            "that merges two accounts, and Reclassify Transactions leaves "
            "the app's own postings where they are."
        )
    for w in wrong:
        words = system_accounts.EVIDENCE[w.role].words
        parts.append(
            f"{_account_words(db, w.account.id)} is "
            f"{_TYPE_WORDS[w.account.account_type]}, but the app posts {words} "
            f"to it, which belong in "
            f"{_TYPE_WORDS[specs[w.role].account_type]}. Change its Type in "
            "the Chart of Accounts (open the account and edit it)."
        )
    total = _q(sum((abs(b) for b in balances.values()), ZERO))
    return Check(
        "system_accounts",
        "Accounts the app posts to on its own",
        "",
        "",
        None,
        None,
        # no money in it (an account of the wrong type, a split holding
        # nothing): no difference figure, so the row reads "Needs a look"
        # and not "Difference $0.00" (#1456); still a problem, still counted
        total if total != ZERO else None,
        False,
        _words(t, " ".join(parts)),
    )


# ── Journal integrity ────────────────────────────────────────────────────


def check_unbalanced(db: Session, as_of: date, t) -> Check:
    """Every transaction balances: its debits equal its credits."""
    rows = (
        db.query(
            Transaction,
            func.coalesce(func.sum(TransactionLine.debit), 0),
            func.coalesce(func.sum(TransactionLine.credit), 0),
        )
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .filter(Transaction.date <= as_of)
        .group_by(Transaction.id)
        .having(
            func.coalesce(func.sum(TransactionLine.debit), 0)
            != func.coalesce(func.sum(TransactionLine.credit), 0)
        )
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    docs = []
    total = ZERO
    for txn, dr, cr in rows:
        off = _q(_d(dr) - _d(cr))
        if off == ZERO:
            continue
        total += abs(off)
        docs.append(
            _txn_doc(
                txn,
                off,
                f"Its debits are {_money(dr)} and its credits {_money(cr)}.",
            )
        )
    return _integrity(
        "journal_balanced",
        "Every transaction balances",
        docs,
        total,
        "Every transaction's debits equal its credits.",
        "{n} out of balance by {total} in all. Open each below: a transaction "
        "whose debits and credits differ was written outside the app's "
        "posting (an import, a repair by hand) and needs its missing line.",
        t,
    )


def check_missing_accounts(db: Session, as_of: date, t) -> Check:
    """No line sits on an account that no longer exists."""
    rows = (
        db.query(TransactionLine, Transaction)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .outerjoin(Account, Account.id == TransactionLine.account_id)
        .filter(Account.id.is_(None), Transaction.date <= as_of)
        .order_by(Transaction.date, Transaction.id)
        .all()
    )
    docs = []
    total = ZERO
    for ln, txn in rows:
        amount = _d(ln.debit) - _d(ln.credit)
        total += abs(amount)
        docs.append(
            _txn_doc(
                txn,
                amount,
                f"A line of {_money(abs(amount))} sits on account id "
                f"{ln.account_id}, which is not in the chart: no report "
                "shows it.",
            )
        )
    return _integrity(
        "journal_accounts",
        "No line on a missing account",
        docs,
        total,
        "Every journal line is on an account in the chart.",
        "{n} on an account no longer in the chart, {total} in all. The "
        "statements leave those lines out; restore the account or move the "
        "lines to one that exists.",
        t,
    )


# kind: (model, is-void condition, number column, source types it posts
# under: its own posting, its edits, its void)
def _voidable():
    return (
        (
            "invoice",
            Invoice,
            Invoice.status == InvoiceStatus.VOID,
            "invoice_number",
        ),
        ("bill", Bill, Bill.status == BillStatus.VOID, "bill_number"),
        (
            "credit_memo",
            CreditMemo,
            CreditMemo.status == CreditMemoStatus.VOID,
            "memo_number",
        ),
        (
            "vendor_credit",
            VendorCredit,
            VendorCredit.status == VendorCreditStatus.VOID,
            "credit_number",
        ),
        ("payment", Payment, Payment.is_voided.is_(True), "reference"),
        ("bill_payment", BillPayment, BillPayment.is_voided.is_(True), "check_number"),
        ("payroll", PayRun, PayRun.status == PayRunStatus.VOID, None),
    )


_DOC_TYPE = {"payroll": "pay_run"}


def check_voided_live(db: Session, as_of: date, t) -> Check:
    """A voided document posts nothing live: its entry and its edits are
    cancelled, account by account, by its void."""
    from app.services.voids import TRANSACTION_KEYED_VOIDS

    docs = []
    total = ZERO
    for kind, model, is_void, number_attr in _voidable():
        voided = db.query(model).filter(is_void).all()
        if not voided:
            continue
        by_id = {d.id: d for d in voided}
        txns = (
            db.query(Transaction)
            .filter(
                or_(
                    Transaction.id.in_(
                        [d.transaction_id for d in voided if d.transaction_id]
                    ),
                    (
                        Transaction.source_type.in_(
                            (kind, f"{kind}_edit", f"{kind}_void")
                        )
                        & Transaction.source_id.in_(list(by_id))
                    ),
                )
            )
            .all()
        )
        owner: dict[int, int] = {}
        for d in voided:
            if d.transaction_id:
                owner[d.transaction_id] = d.id
        for txn in txns:
            if txn.id not in owner and txn.source_id in by_id:
                owner[txn.id] = txn.source_id
        # a reversal of one of those entries keyed by transaction id
        for rev in db.query(Transaction).filter(
            Transaction.source_type.in_(TRANSACTION_KEYED_VOIDS),
            Transaction.source_id.in_(list(owner)),
        ):
            owner.setdefault(rev.id, owner[rev.source_id])
        if not owner:
            continue
        net: dict[int, dict[int, Decimal]] = defaultdict(
            lambda: defaultdict(lambda: ZERO)
        )
        # the inventory pool's residue, posted under a void's source when a
        # sale's reversal fills a hole carried at another cost (#647/W-60),
        # is the pool's revaluation, not the document's posting (#1022)
        from app.services.inventory_service import RESIDUE_MARK

        for ln in (
            db.query(TransactionLine)
            .join(Transaction, TransactionLine.transaction_id == Transaction.id)
            .filter(
                TransactionLine.transaction_id.in_(list(owner)),
                Transaction.date <= as_of,
                ~Transaction.description.contains(RESIDUE_MARK),
            )
        ):
            net[owner[ln.transaction_id]][ln.account_id] += _d(ln.debit) - _d(ln.credit)
        for doc_id, accounts in net.items():
            live = {a: _q(v) for a, v in accounts.items() if _q(v) != ZERO}
            if not live:
                continue
            amount = sum((abs(v) for v in live.values()), ZERO) / 2
            total += amount
            d = by_id[doc_id]
            number = getattr(d, number_attr, None) if number_attr else None
            if kind == "payroll":
                number = d.pay_date.isoformat()  # "Pay run" is its type (#932)
            docs.append(
                _doc(
                    _DOC_TYPE.get(kind, kind),
                    doc_id,
                    number or doc_id,
                    amount,
                    "It is void, but its postings still leave "
                    + ", ".join(
                        f"{_money(v)} on {_account_words(db, a)}"
                        for a, v in sorted(live.items())
                        if db.get(Account, a) is not None
                    )
                    + ". The void did not reverse all of it.",
                )
            )
    return _integrity(
        "journal_voids",
        "A voided document posts nothing",
        docs,
        total,
        "Every voided document's postings are reversed in full.",
        "{n} voided but still posting, {total} in all. Open each below: its "
        "void left part of its entry standing, so the account still carries "
        "a document that no longer exists.",
        t,
    )


# The payables documents a QuickBooks Online import carries onto 2000 with no
# posting of their own: their balance is the imported history's (#713).
_CARRIED_KINDS = ("bill", "vendor_credit", "bill_payment")


def check_missing_entries(db: Session, as_of: date, t) -> Check:
    """No posted document lacks its journal entry: an invoice, bill,
    payment, bill payment, credit memo, vendor credit or pay run that was
    posted (not a draft, not void, not zero) with no entry, and no payment
    marked deposited by an entry that is not there."""
    from app.services.qbo_export_import import is_carried_payable

    existing = {tid for (tid,) in db.query(Transaction.id)}
    carried_ap = control_accounts.find(db, "2000")

    def lacks(tid):
        return tid is None or tid not in existing

    docs = []
    total = ZERO
    specs = (
        (
            "invoice",
            Invoice,
            "invoice_number",
            "total",
            (Invoice.status.notin_([InvoiceStatus.DRAFT, InvoiceStatus.VOID]),),
            Invoice.date,
        ),
        (
            "bill",
            Bill,
            "bill_number",
            "total",
            (Bill.status.notin_([BillStatus.DRAFT, BillStatus.VOID]),),
            Bill.date,
        ),
        (
            "credit_memo",
            CreditMemo,
            "memo_number",
            "total",
            (
                CreditMemo.status.notin_(
                    [CreditMemoStatus.DRAFT, CreditMemoStatus.VOID]
                ),
            ),
            CreditMemo.date,
        ),
        (
            "vendor_credit",
            VendorCredit,
            "credit_number",
            "total",
            (
                VendorCredit.status.notin_(
                    [VendorCreditStatus.DRAFT, VendorCreditStatus.VOID]
                ),
            ),
            VendorCredit.date,
        ),
        (
            "payment",
            Payment,
            "reference",
            "amount",
            (Payment.is_voided.isnot(True),),
            Payment.date,
        ),
        (
            "bill_payment",
            BillPayment,
            "check_number",
            "amount",
            (BillPayment.is_voided.isnot(True),),
            BillPayment.date,
        ),
    )
    # The QuickBooks Online import carries a company's open invoices and
    # unapplied payments over as documents with no entry of their own, on
    # purpose: the imported Journal already posted them, and an entry each
    # would double A/R. They are not missing anything (#914).
    from app.services.qbo_export_import import is_carried_invoice, is_carried_payment

    carried = {"invoice": is_carried_invoice, "payment": is_carried_payment}
    for kind, model, number_attr, amount_attr, conds, date_col in specs:
        for d in db.query(model).filter(*conds, date_col <= as_of):
            amount = _d(getattr(d, amount_attr))
            if amount == ZERO or not lacks(d.transaction_id):
                continue
            if kind in _CARRIED_KINDS and is_carried_payable(db, d, carried_ap):
                continue  # on 2000 by the imported history, by design (#713)
            if kind in carried and carried[kind](db, d):
                continue
            total += abs(amount)
            docs.append(
                _doc(
                    kind,
                    d.id,
                    getattr(d, number_attr, None) or d.id,
                    amount,
                    "Posted, but it has no journal entry: the ledger never "
                    f"received its {_money(amount)}.",
                )
            )
    for run in db.query(PayRun).filter(
        PayRun.status == PayRunStatus.PROCESSED, PayRun.pay_date <= as_of
    ):
        if lacks(run.transaction_id) and _d(run.total_gross) != ZERO:
            total += abs(_d(run.total_gross))
            docs.append(
                _doc(
                    "pay_run",
                    run.id,
                    run.pay_date.isoformat(),  # "Pay run" is its type (#932)
                    run.total_gross,
                    "Processed, but it has no journal entry.",
                )
            )
    # a payment line marked deposited by an entry that is not there
    for ln, txn in (
        db.query(TransactionLine, Transaction)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            TransactionLine.deposit_transaction_id.isnot(None),
            Transaction.date <= as_of,
        )
    ):
        if ln.deposit_transaction_id in existing:
            continue
        total += abs(_d(ln.debit))
        docs.append(
            _txn_doc(
                txn,
                ln.debit,
                f"Marked deposited by entry {ln.deposit_transaction_id}, which "
                "is not in the ledger, so it is neither waiting nor in the bank.",
            )
        )
    return _integrity(
        "journal_entries",
        "No posted document without its entry",
        docs,
        total,
        "Every posted document has its journal entry.",
        "{n} posted with no journal entry, {total} in all. The reports that "
        "read the documents count them and the ledger does not; open each "
        "below and save it again, or void it.",
        t,
    )


def _integrity(
    key, name, docs, total, pass_text, diff_text, t, noun=("document", "documents")
) -> Check:
    if not docs:
        return Check(key, name, "", "", None, None, ZERO, True, _words(t, pass_text))
    shown, more = _cap(docs)
    n = len(docs)
    said = f"One {noun[0]} is" if n == 1 else f"{n} {noun[1]} are"
    sentence = diff_text.format(n=said, total=_money(total))
    return Check(
        key,
        name,
        "",
        "",
        None,
        None,
        _q(total),
        False,
        _words(t, sentence),
        [_doc_words(t, d) for d in shown],
        more,
    )


# ── stored figures (#1843) ───────────────────────────────────────────────
#
# A document's balance, an account's and an item's count are stored on their
# rows. What each should be is defined once, by a view in the database
# (app/db_definitions.py), and these rows hold every stored figure to it,
# document by document: two that are off by the same amount in opposite
# directions leave every total right and are still named here.


def _stored(db, key, name, what, as_of, today, t, find, doc, **words) -> Check:
    """A stored figure's row: `find` returns the differences
    (services/stored_figures.py), `doc` names one."""
    if as_of != today:
        return _today_only(key, name, "", "", what, as_of, t)
    by_row: dict[int, list] = {}
    for d in find(db):
        by_row.setdefault(d.row.id, []).append(d)
    docs = [doc(found) for found in by_row.values()]
    total = sum((abs(_d(d["amount"])) for d in docs), ZERO)
    return _integrity(key, name, docs, total, t=t, **words)


def _settlement_doc(kind: str, number: str, paid_words: str):
    """An invoice or a bill whose stored amounts are not its definition's."""

    def doc(found) -> dict:
        said = {d.column: d for d in found}
        why = []
        due, paid = said.get("balance_due"), said.get("amount_paid")
        if due is not None:
            why.append(
                f"Its balance due is {_money(due.stored)}; its total less what "
                f"was paid and credited on it is {_money(due.defined)}."
            )
        if paid is not None:
            why.append(
                f"Its amount paid is {_money(paid.stored)}; {paid_words} "
                f"come to {_money(paid.defined)}."
            )
        row = found[0].row
        return _doc(
            kind, row.id, getattr(row, number), (due or paid).amount, " ".join(why)
        )

    return doc


def check_invoice_balances(db: Session, as_of: date, today: date, t) -> Check:
    """Every invoice's amount paid and balance due are what its payments and
    credits make them."""
    from app.services import stored_figures

    return _stored(
        db,
        "invoice_balances",
        "Every invoice's balance is its total less its payments",
        "An invoice's balance due",
        as_of,
        today,
        t,
        stored_figures.invoices,
        _settlement_doc(
            "invoice", "invoice_number", "the payments and credits applied to it"
        ),
        noun=("invoice", "invoices"),
        pass_text="Every invoice's amount paid and balance due are what the "
        "payments and credits applied to it make them.",
        diff_text="{n} stored with a balance that the payments and credits "
        "applied do not explain, {total} in all. The customer's balance, the "
        "A/R Aging and the statement read the payments and credits; the "
        "invoice and the Invoices list show the figure stored on it.",
    )


def check_bill_balances(db: Session, as_of: date, today: date, t) -> Check:
    """The same for every bill."""
    from app.services import stored_figures

    return _stored(
        db,
        "bill_balances",
        "Every bill's balance is its total less its payments",
        "A bill's balance due",
        as_of,
        today,
        t,
        stored_figures.bills,
        _settlement_doc(
            "bill", "bill_number", "the payments and vendor credits applied to it"
        ),
        noun=("bill", "bills"),
        pass_text="Every bill's amount paid and balance due are what the "
        "payments and vendor credits applied to it make them.",
        diff_text="{n} stored with a balance that the payments and vendor "
        "credits applied do not explain, {total} in all. The vendor's balance "
        "and the A/P Aging read the payments and credits; the bill and the "
        "Bills list show the figure stored on it.",
    )


def check_credits_remaining(db: Session, as_of: date, today: date, t) -> Check:
    """What is stored as left of each credit memo and vendor credit is its
    total less what was applied and paid back."""
    from app.services import stored_figures

    key, name = (
        "credits_remaining",
        "What is left of every credit is its total less what was used",
    )
    if as_of != today:
        return _today_only(key, name, "", "", "What is left of a credit", as_of, t)

    def doc(d) -> dict:
        memo = isinstance(d.row, CreditMemo)
        return _doc(
            "credit_memo" if memo else "vendor_credit",
            d.row.id,
            d.row.memo_number if memo else d.row.credit_number,
            d.amount,
            f"It says {_money(d.stored)} is left; its total less what was "
            f"applied{' and refunded' if memo else ''} is {_money(d.defined)}.",
        )

    found = [
        doc(d)
        for d in stored_figures.credit_memos(db) + stored_figures.vendor_credits(db)
    ]
    return _integrity(
        key,
        name,
        found,
        sum((abs(_d(d["amount"])) for d in found), ZERO),
        "What is left of every credit memo and vendor credit is its total less "
        "what was applied and refunded.",
        "{n} stored with more or less left than was used of it, {total} in "
        "all. Open each below and compare what it was applied to.",
        t,
        noun=("credit", "credits"),
    )


def check_account_balances(db: Session, as_of: date, today: date, t) -> Check:
    """Every account's stored balance is what its ledger lines add up to."""
    from app.services import stored_figures

    def doc(found) -> dict:
        d = found[0]
        return _doc(
            "account",
            d.row.id,
            _account_words(db, d.row.id),
            d.amount,
            f"Its balance is stored as {_money(d.stored)}; its entries add up "
            f"to {_money(d.defined)}.",
        )

    return _stored(
        db,
        "account_balances",
        "Every account's balance is the sum of its entries",
        "An account's stored balance",
        as_of,
        today,
        t,
        stored_figures.accounts,
        doc,
        noun=("account", "accounts"),
        pass_text="Every account's balance on the Chart of Accounts is the sum "
        "of its entries.",
        diff_text="{n} stored with a balance its entries do not add up to, "
        "{total} in all. The reports read the entries; the Chart of Accounts "
        "shows the stored balance. SlowBooks Pro puts these right each time it "
        "starts.",
    )


def check_items_on_hand(db: Session, as_of: date, today: date, t) -> Check:
    """Every item's quantity on hand is what its movements add up to."""
    from app.services import stored_figures

    if as_of != today:
        return _today_only(
            "items_on_hand",
            "Every item's count is the sum of its movements",
            "",
            "",
            "An item's quantity on hand",
            as_of,
            t,
        )

    def count(value) -> str:
        text = f"{_d(value):,.4f}".rstrip("0").rstrip(".")
        return text or "0"

    docs = []
    total = ZERO
    for d in stored_figures.items(db):
        # money: the count that is off at the item's average cost
        worth = _q(d.amount * _d(d.row.avg_cost))
        total += abs(worth)
        docs.append(
            _doc(
                "item",
                d.row.id,
                d.row.name,
                worth,
                f"It says {count(d.stored)} on hand; its movements add up to "
                f"{count(d.defined)}.",
            )
        )
    return _integrity(
        "items_on_hand",
        "Every item's count is the sum of its movements",
        docs,
        total,
        "Every item's quantity on hand is the sum of its movements.",
        "{n} counted differently from what was bought, sold and adjusted, "
        "{total} in all at average cost.",
        t,
        noun=("item", "items"),
    )


def check_customer_statements(db: Session, as_of: date, today: date, t) -> Check:
    """Every customer's statement ends on the balance their page shows, all
    documents counted whatever their date."""
    from app.models.contacts import Customer
    from app.routes.reports.receivables import statement_activity
    from app.services.contact_balances import customer_balances
    from app.services.statement_source import StatementSource

    key, name = (
        "customer_statements",
        "Every customer's statement ends on their balance",
    )
    if as_of != today:
        return _today_only(key, name, "", "", "A customer's balance", as_of, t)
    source = StatementSource(db, date.max, everyone=True)
    balances = customer_balances(db)
    docs = []
    for customer in db.query(Customer).order_by(Customer.name, Customer.id):
        # the page's balance: the customer's own and that of the
        # sub-customers billed with it, which the statement carries too
        balance = sum(
            (
                balances.get(cid, ZERO)
                for cid in (customer.id, *source.subs(customer.id))
            ),
            ZERO,
        )
        ending = _q(statement_activity(db, customer, date.max, source)["balance_due"])
        if ending != _q(balance):
            docs.append(
                _doc(
                    "customer",
                    customer.id,
                    customer.name,
                    ending - _q(balance),
                    f"Their statement ends on {_money(ending)}; their balance "
                    f"is {_money(balance)}.",
                )
            )
    return _integrity(
        key,
        name,
        docs,
        sum((abs(_d(d["amount"])) for d in docs), ZERO),
        "Every customer's statement, dated to include every document, ends on "
        "the balance their page shows.",
        "{n} shown a statement that ends on another figure than their "
        "balance, {total} in all.",
        t,
        noun=("customer", "customers"),
    )


def check_vendor_aging_rows(db: Session, as_of: date, today: date, t) -> Check:
    """Every vendor's balance is what the A/P Aging works out for them, all
    documents counted whatever their date. There is no vendor statement; the
    aging is the other place a vendor's figure is shown."""
    from app.models.contacts import Vendor
    from app.services.contact_balances import vendor_balances

    key, name = "vendor_agings", "Every vendor's balance is their A/P Aging figure"
    if as_of != today:
        return _today_only(key, name, "", "", "A vendor's balance", as_of, t)
    balances = vendor_balances(db)
    aged = vendor_balances(db, as_of=date.max)
    names = {vid: vname for vid, vname in db.query(Vendor.id, Vendor.name)}
    docs = [
        _doc(
            "vendor",
            vid,
            names.get(vid, ""),
            _q(balances.get(vid, ZERO)) - _q(aged.get(vid, ZERO)),
            f"The vendor's balance is {_money(balances.get(vid, ZERO))}; the A/P "
            f"Aging works out {_money(aged.get(vid, ZERO))}.",
        )
        for vid in sorted(set(balances) | set(aged))
        if _q(balances.get(vid, ZERO)) != _q(aged.get(vid, ZERO))
    ]
    return _integrity(
        key,
        name,
        docs,
        sum((abs(_d(d["amount"])) for d in docs), ZERO),
        "Every vendor's balance is the figure the A/P Aging works out for them, "
        "with every document counted.",
        "{n} shown one balance on their page and another by the A/P Aging, "
        "{total} in all.",
        t,
        noun=("vendor", "vendors"),
    )


def check_cash_basis(db: Session, as_of: date, t) -> Check:
    """The cash basis is worked out from the documents (#1843), so there is
    nothing stored to be wrong. The row says that every entry balances on it
    and stands on an account of the chart; how many entries a closed period
    keeps as it was filed; and which entries read differently from the
    cash-basis lines an older version wrote, which nothing uses any more: not
    a problem, and named for someone holding an older report."""
    from app.services import cash_ledger

    key, name = "cash_basis_lines", "The cash basis, worked out from the payments"
    broken = [
        _txn_doc(
            txn,
            amount,
            "is out of balance on the cash basis, or needs an account the chart "
            "does not have",
        )
        for txn, amount in cash_ledger.does_not_hold(db, as_of)
    ]
    if broken:
        return _integrity(
            key,
            name,
            broken,
            sum((abs(_d(d["amount"])) for d in broken), ZERO),
            "",
            "{n} not whole on the cash basis, {total} in all. The accrual reports "
            "are not affected; the cash-basis Profit & Loss, Balance Sheet and "
            "Sales Tax report are. Check that Accounts Receivable (1100) and "
            "Accounts Payable (2000) are in the Chart of Accounts.",
            t,
        )
    said = [
        "What each payment recognizes on the cash basis is worked out from the "
        "invoices and bills it paid, and every entry balances."
    ]
    held = cash_ledger.held_as_filed(db, as_of)
    if held:
        entries = "entry keeps" if held == 1 else "entries keep"
        said.append(
            f"{held:,} {entries} the cash-basis lines filed when the period was "
            "closed; later changes do not move them."
        )
    differ = cash_ledger.older_lines_differ(db, as_of)
    docs = [
        _txn_doc(
            d.transaction,
            d.amount,
            "reads differently from the cash-basis lines an older version wrote",
        )
        for d in differ
    ]
    if docs:
        total = sum((d.amount for d in differ), ZERO)
        one = len(docs) == 1
        said.append(
            f"{len(docs):,} {'entry reads' if one else 'entries read'} differently "
            f"from the cash-basis lines an older version wrote, {_money(total)} in "
            "all. Those lines are no longer used and there is nothing to fix; the "
            "list is for comparing with an older report."
        )
    shown, more = _cap(docs)
    return Check(
        key,
        name,
        "",
        "",
        None,
        None,
        ZERO,
        True,
        _words(t, " ".join(said)),
        [_doc_words(t, d) for d in shown],
        more,
    )


def _update_rows(db: Session, as_of: date, t) -> list[Check]:
    """What the update from an older version corrected (services/realign.py):
    no rows when it moved nothing, or for a date before it ran. Not a
    difference: it is done, and kept here to be read."""
    from app.services import realign

    found = realign.record(db)
    if found is None:
        return []
    ran = datetime.fromisoformat(found["at"]).astimezone().date()
    if as_of < ran:
        return []

    def row(key, name, count, nothing_behind, sentence) -> Check:
        shown = realign.changes(db, found, nothing_behind, limit=MAX_DOCUMENTS)
        docs = [
            {
                **_doc(
                    c["type"],
                    c["document_id"],
                    c["number"],
                    None,
                    realign.said_and_says(c),
                ),
                "type_label": c["type_label"],
            }
            for c in shown
        ]
        return Check(
            key,
            name,
            "",
            "",
            None,
            None,
            ZERO,
            True,
            _words(t, sentence),
            [_doc_words(t, d) for d in docs],
            count - len(docs),
        )

    rows, version = [], found["version"]
    unpaid = found["paid_with_nothing_behind"]
    others = found["changed"] - unpaid
    when = f"The update to {version} on {ran.isoformat()}"
    if unpaid:
        one = unpaid == 1
        rows.append(
            row(
                "update_paid_without_payment",
                "Stored as paid, with no payment on record",
                unpaid,
                True,
                f"{when} found {unpaid:,} {'document' if one else 'documents'} "
                "stored as paid with no payment or credit on record, and "
                f"{'it now shows' if one else 'each now shows'} what is owed on "
                "it. Nothing in the ledger changed. If one was paid, look for "
                "the money in the bank register and the account history before "
                "recording a payment, so it is not entered twice.",
            )
        )
    if others:
        one = others == 1
        rows.append(
            row(
                "update_corrected",
                f"Corrected by the update to {version}",
                others,
                False,
                f"{when} corrected the stored figures of {others:,} "
                f"{'record' if one else 'records'} an older version had left "
                "out of step, from the payments, credits, entries and stock "
                "movements behind them. Nothing in the ledger changed; the list "
                "says what each said before."
                + "".join(f" {said}" for said in realign.about_items(found)),
            )
        )
    recorded = found.get(realign.RECORDED, 0)
    if recorded:
        items = realign.starting_quantities(db, found, MAX_DOCUMENTS)
        rows.append(
            Check(
                "update_starting_quantities",
                f"Starting quantities recorded by the update to {version}",
                "",
                "",
                None,
                None,
                ZERO,
                True,
                _words(t, realign.about_starting_quantities(found, ran.isoformat())),
                [
                    _doc_words(
                        t,
                        _doc(
                            "item",
                            i["id"],
                            i["name"],
                            None,
                            f"A starting quantity of {i['quantity']} is recorded "
                            "as a stock movement. Its count did not change.",
                        ),
                    )
                    for i in items
                ],
                recorded - len(items),
            )
        )
    return rows


# ── the report ───────────────────────────────────────────────────────────


def _label_invoices_by_their_face(db: Session, rows, t) -> None:
    """An invoice-kind document is named from its own face, as its PDF and
    its ledger line name it (donor_documents.document_label): Invoice,
    Pledge, Sales Receipt or Donation Receipt. The company's word alone
    called a nonprofit's program-fee invoice a Pledge (#940); the sentences
    keep the company's words (#933)."""
    from app.services.donor_documents import document_label

    for r in rows:
        for d in r.documents or []:
            if d.get("type") != "invoice" or d.get("id") is None:
                continue
            inv = db.get(Invoice, d["id"])
            if inv is not None:
                d["type_label"] = document_label(inv, t)


def tied_accounts(db: Session) -> dict[int, tuple[str, str]]:
    """{account id: (the Books Check row's control label, what keeps the
    sub-ledger beside it)} for every account a Books Check row sets beside a
    sub-ledger: read from the same lookups the rows make, so it cannot drift
    from them. A line posted to one of these by a document that is not part
    of its sub-ledger (an invoice line on an item pointed at it, W-196)
    moves the account and not the sub-ledger, and puts that row out by the
    line. The retainage rows are a contractor's, but their accounts are
    tied whatever the company type, so a switch to construction mode finds
    nothing posted to them out of turn."""
    from app.services.accrued_job_costs import account_id as accrued_id
    from app.services.inventory_service import get_inventory_asset_account_id
    from app.services.retainage_report import (
        PAYABLE_ACCOUNT,
        RECEIVABLE_ACCOUNT,
        retainage_account,
    )
    from app.services.undeposited_funds import uf_account_id
    from app.models.items import Item

    out: dict[int, tuple[str, str]] = {}

    def put(account_id, label, keeper):
        if account_id is not None and account_id not in out:
            out[account_id] = (label, keeper)

    put(
        control_accounts.find(db, "1100"),
        "Accounts Receivable",
        "the invoices and customer payments",
    )
    put(
        control_accounts.find(db, "2000"),
        "Accounts Payable",
        "the bills and bill payments",
    )
    put(
        uf_account_id(db),
        "Undeposited Funds",
        "the customer payments waiting to be deposited",
    )
    inventory = db.query(Account).filter(Account.account_number == "1300").first()
    if inventory is not None:
        put(inventory.id, "Inventory", "the stock items' quantity and cost")
    for item in db.query(Item).filter(Item.track_inventory.is_(True)):
        put(
            get_inventory_asset_account_id(db, item),
            "Inventory",
            "the stock items' quantity and cost",
        )
    for acct_id in _payroll_liability_accounts(db):
        put(acct_id, "Payroll Liabilities", "the pay runs and what was paid of them")
    put(
        control_accounts.find(db, "2200"),
        "Sales Tax Payable",
        "the sales tax the invoices charge and the tax payments",
    )
    # the row's control label: the account as the chart names it (#1488)
    accrued = accrued_id(db)
    if accrued is not None:
        put(accrued, _accrued_name(db, accrued), "the job cost accruals")
    for name, keeper in (
        (RECEIVABLE_ACCOUNT, "the retainage held on pay applications"),
        (PAYABLE_ACCOUNT, "the retainage held from subcontractors' bills"),
    ):
        acct = retainage_account(db, name)
        if acct is not None:
            put(acct.id, name, keeper)
    return out


def books_check(db: Session, as_of: Optional[date] = None) -> dict:
    """Every pair, as of a date (today by default): the rows, how many
    differ, and the sentence the dashboard widget shows."""
    from app.services.terminology import terms_from_db

    today = date.today()
    as_of = as_of or today
    t = terms_from_db(db)
    from app.services.account_label import label_for

    accounts = db.query(Account).all()
    token = _chart_labels.set(
        tuple(
            sorted(
                {label_for(a, db) for a in accounts}
                | {a.name for a in accounts if a.name},
                key=len,
                reverse=True,
            )
        )
    )
    try:
        return _books_check_rows(db, as_of, today, t)
    finally:
        _chart_labels.reset(token)


def _books_check_rows(db: Session, as_of: date, today: date, t) -> dict:
    rows = [
        check_ar_aging(db, as_of, t),
        check_customer_balances(db, as_of, today, t),
        check_ap_aging(db, as_of, t),
        check_vendor_balances(db, as_of, today, t),
        check_undeposited_funds(db, as_of, today, t),
        check_inventory(db, as_of, today, t),
        check_payroll_liabilities(db, as_of, t),
        check_sales_tax(db, as_of, t),
    ]
    accrued = check_accrued_job_costs(db, as_of, t)
    if accrued is not None:
        rows.append(accrued)
    if t.is_construction:
        rows += _retainage_rows(db, as_of, t)
    rows += [
        check_invoice_balances(db, as_of, today, t),
        check_bill_balances(db, as_of, today, t),
        check_credits_remaining(db, as_of, today, t),
        check_customer_statements(db, as_of, today, t),
        check_vendor_aging_rows(db, as_of, today, t),
        check_account_balances(db, as_of, today, t),
        check_items_on_hand(db, as_of, today, t),
        *_update_rows(db, as_of, t),
        check_cash_basis(db, as_of, t),
        check_unbalanced(db, as_of, t),
        check_missing_accounts(db, as_of, t),
        check_voided_live(db, as_of, t),
        check_missing_entries(db, as_of, t),
    ]
    note = check_system_accounts(db, as_of, t)
    if note is not None:
        rows.append(note)
    for r in rows:
        r.name = _words(t, r.name)
        r.subledger_label = _words(t, r.subledger_label)
        r.control_label = _words(t, r.control_label)
    _label_invoices_by_their_face(db, rows, t)
    differences = sum(1 for r in rows if r.ok is False)
    looks = sum(1 for r in rows if r.ok is False and r.difference is None)
    return {
        "as_of": as_of.isoformat(),
        "basis": "accrual",
        "rows": [r.as_dict() for r in rows],
        # every row with a problem, money or not (the card's count and colour)
        "differences": differences,
        "checked": sum(1 for r in rows if r.ok is not None),
        "summary": summary_sentence(differences, as_of, today, looks),
    }


def summary_sentence(differences: int, as_of: date, today: date, looks: int = 0) -> str:
    """The dashboard card's sentence: "Your books agree with themselves as
    of today", or "2 differences — open Books Check". `differences` counts
    every row with a problem; `looks` those of them with no money in them
    (#1456: an account of the wrong type), which are not called a
    difference: "1 check needs a look", "2 differences and 1 check that
    needs a look"."""
    when = "today" if as_of == today else as_of.isoformat()
    if not differences:
        return f"Your books agree with themselves as of {when}."
    on = "" if as_of == today else f" as of {when}"
    money = differences - looks
    said = []
    if money:
        said.append(f"{money} {'difference' if money == 1 else 'differences'}")
    if looks:
        checks = "check" if looks == 1 else "checks"
        need = "needs" if looks == 1 else "need"
        said.append(
            f"{looks} {checks} that {need} a look"
            if money
            else f"{looks} {checks} {need} a look"
        )
    return f"{' and '.join(said)}{on} — open Books Check."
