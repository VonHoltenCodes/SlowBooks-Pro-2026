"""Reclassify (#337): move many lines to another account, class or job at once.

Catching up a client's books means parking the unfamiliar in a holding
account ("Other expenses") and moving each item once the client answers.
Each move was an edit of one transaction. This tool does them together:
pick an account and a period, see its lines, tick the ones to move, choose
the account they belong on (and a class), preview, then post the move as
one audited change, every moved line listed in the result.

What moves: a line the bookkeeper chose the account for. A journal entry's
lines, a register entry's, a check's, a card charge's, an expense's, a
bill's expense lines (the bill's own line follows, so the bill and its
posting agree), an import's. What stays: the bank side of an entry (the
register's), Accounts Receivable and Payable (the documents'), a line whose
account comes from the item on an invoice, a sales receipt or a credit
memo, payroll, depreciation and the system's own postings, and anything
voided. Each line says why when it will not move.

A move dated into a closed period takes the closing-date password, like
any other change there, and shows on the Closing Date Exceptions report.
The audit log carries one event for the move, naming every line, and the
change to each line.

The job (#674) moves the same way: a line's job is its own, else the
entry's (``job_attribution``), and the job reports read exactly that, so
setting the line's job (and the bill line's, which the vendor-by-job report
reads) is the whole move. A job cost entry, payroll and the rest post their
own lines and do not move at all, so no stored job cost record is left
behind on the old job. Taking the job off a line whose entry itself is on
a job is refused with a sentence: the line would fall back to the entry's
job, so the entry is where it changes. A line already billed to the job's
customer keeps its job.

The payee filter (#394): an unrecognized vendor is parked in Other
expenses until the client says what it was, so the list takes a vendor
(or a payee name) beside the account and period and shows that one's
lines. Each line's payee reads the same as the bank register's (reusing
``bank_register.payees_for``): a bill's or expense's vendor, else the
payee read off a bank entry, check or card charge; a journal entry has
none. A vendor chosen as the filter matches a line that names the vendor,
or one whose resolved payee contains the vendor's name (case aside), so
the bank-feed spelling (HOME DEPOT #4521 JOLIET IL) and the check memos
(Home Depot — lumber, Check 1042 - Home Depot) come along, not the exact
name alone.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.services import job_cost_billing
from app.services.account_label import label_for
from app.models.accounts import Account
from app.models.bills import Bill, BillLine
from app.models.classes import TxnClass
from app.models.contacts import Vendor
from app.models.jobs import Job
from app.models.transactions import Transaction, TransactionLine

# The documents and postings whose account was chosen by hand: these lines
# move. Journals of their own (hand-typed, imported, migrated) are listed by
# app.routes.journal._journal_sources at call time.
REGISTER_SOURCES = frozenset(
    {"bank_entry", "check", "cc_charge", "expense", "accountants_copy", "qbo_ledger"}
)
BILL_SOURCES = frozenset({"bill", "bill_edit"})

SOURCE_LABELS = {
    "manual": "Journal entry",
    "wip_adjustment": "WIP adjusting entry",
    "wip_reversal": "WIP adjusting entry reversal",
    "qbo_journal": "Journal entry",
    "iif_import": "Imported journal",
    "qb_ledger_import": "Imported journal",
    "qbo_ledger": "Imported entry",
    "opening_balance": "Opening balance",
    "item_opening": "Opening inventory",
    "accountants_copy": "Accountant's entry",
    "bank_entry": "Bank entry",
    "check": "Check",
    "cc_charge": "Card charge",
    "expense": "Expense",
    "bill": "Bill",
    "bill_edit": "Bill",
    "bill_payment": "Bill payment",
    "invoice": "Invoice",
    "invoice_edit": "Invoice",
    "payment": "Payment",
    "payment_refund": "Refund",
    "credit_memo_refund": "Refund",
    "payment_return": "Returned check",
    "deposit": "Deposit",
    "credit_memo": "Credit memo",
    "vendor_credit": "Vendor credit",
    "transfer": "Transfer",
    "payroll": "Payroll",
    "depreciation": "Depreciation",
    "asset_acquisition": "Fixed asset",
    "sales_tax_payment": "Sales tax payment",
    "late_fee": "Late fee",
    "commission_closing": "Commission closing",
    "trust_receipt": "Trust receipt",
    "trust_payment": "Trust payment",
    "trust_commission": "Commission from trust",
    "trust_own_in": "Own funds put in trust",
    "trust_own_fee": "Trust service charge",
    "trust_own_out": "Own funds out of trust",
    "adjustment": "Inventory adjustment",
    "inventory_adjustment": "Inventory adjustment",
}


def source_label(source_type: str | None) -> str:
    source = source_type or ""
    if source in SOURCE_LABELS:
        return SOURCE_LABELS[source]
    if source.endswith("_void"):
        return source_label(source[: -len("_void")]) + " (void)"
    if source.endswith("_import"):
        return "Migrated entry"
    return source.replace("_", " ").capitalize() or "Entry"


def _journal_sources() -> set[str]:
    from app.routes.journal import _journal_sources as sources

    return set(sources())


def _control_ids(db: Session) -> dict[int, str]:
    """Accounts Receivable and Payable, by id: the documents' side."""
    from app.services.accounting import get_ap_account_id, get_ar_account_id

    found = {}
    for finder, name in (
        (get_ar_account_id, "Accounts Receivable"),
        (get_ap_account_id, "Accounts Payable"),
    ):
        try:
            found[finder(db)] = name
        except Exception:
            continue
    return found


def account_words(acct: Account | None) -> str:
    if acct is None:
        return ""
    return label_for(acct)


def _account_out(acct: Account | None) -> dict | None:
    if acct is None:
        return None
    return {
        "id": acct.id,
        "account_number": acct.account_number,
        "name": acct.name,
        "label": account_words(acct),
    }


def _class_out(cls: TxnClass | None) -> dict | None:
    if cls is None:
        return None
    return {"id": cls.id, "name": cls.name}


def _job_out(job: Job | None) -> dict | None:
    if job is None:
        return None
    return {"id": job.id, "name": job.full_name}


def _voided_ids(db: Session, txn_ids: list[int]) -> set[int]:
    """The transactions among these that a `<type>_void` reversal voided.
    Routed through app/services/voids.py so a document-keyed void (a payment,
    a bill) is told from a transaction-keyed one (#448); reversals themselves
    are caught separately by the endswith("_void") check in verdict()."""
    from app.services.voids import voided_transaction_ids

    return voided_transaction_ids(db, txn_ids)


def _bill_lines_by_bill(db: Session, bill_ids: set[int]) -> dict[int, list[BillLine]]:
    if not bill_ids:
        return {}
    out: dict[int, list[BillLine]] = {}
    for ln in (
        db.query(BillLine)
        .filter(BillLine.bill_id.in_(bill_ids))
        .order_by(BillLine.line_order, BillLine.id)
        .all()
    ):
        out.setdefault(ln.bill_id, []).append(ln)
    return out


def _paired_bill_line(
    txn: Transaction, line: TransactionLine, bill_lines
) -> BillLine | None:
    """The bill's own line behind a posted line: the k-th bill line on the
    account for the k-th posted line on it (a bill posts its lines in
    order, each to its account)."""
    on_account = [
        ln
        for ln in sorted(txn.lines, key=lambda x: x.id)
        if ln.account_id == line.account_id
    ]
    try:
        k = on_account.index(line)
    except ValueError:
        return None
    candidates = [bl for bl in bill_lines if bl.account_id == line.account_id]
    return candidates[k] if k < len(candidates) else None


class _Context:
    """What every line's verdict needs, loaded once."""

    def __init__(self, db: Session, lines: list[TransactionLine]):
        from app.services.terminology import terms_from_db

        self.db = db
        self.terms = terms_from_db(db)
        self.journal_sources = _journal_sources()
        self.control = _control_ids(db)
        txn_ids = sorted({ln.transaction_id for ln in lines})
        self.voided = _voided_ids(db, txn_ids)
        bill_ids = {
            ln.transaction.source_id
            for ln in lines
            if (ln.transaction.source_type or "") in BILL_SOURCES
            and ln.transaction.source_id
        }
        self.bills = (
            {b.id: b for b in db.query(Bill).filter(Bill.id.in_(bill_ids)).all()}
            if bill_ids
            else {}
        )
        self.bill_lines = _bill_lines_by_bill(db, bill_ids)
        vendor_ids = {b.vendor_id for b in self.bills.values() if b.vendor_id} | {
            ln.transaction.source_id
            for ln in lines
            if (ln.transaction.source_type or "") == "expense"
            and ln.transaction.source_id
        }
        self.vendors = (
            {v.id: v for v in db.query(Vendor).filter(Vendor.id.in_(vendor_ids)).all()}
            if vendor_ids
            else {}
        )
        # The payee each line shows reads the same as the bank register's,
        # so the two never disagree (reusing payees_for; an IIF card charge
        # with no "CC Charge:" prefix keeps its payee instead of going blank).
        from app.services.bank_register import document_names, payees_for

        txns = list({ln.transaction.id: ln.transaction for ln in lines}.values())
        self.payee_names = payees_for(db, txns) if txns else {}
        # a nonprofit's invoice rows by their own document (Invoice, Pledge,
        # Donation Receipt), as the General Ledger names them; empty on any
        # other company
        self.doc_names = document_names(db, txns) if txns else {}

    def label(self, source_type: str | None, txn: Transaction | None = None) -> str:
        """source_label, with a job's own postings named in the company's
        words ("Grant cost" on a nonprofit), and a nonprofit's invoice row
        (its void and its edit too) by its own document, as the General
        Ledger names it: "Pledge", "Pledge (void)". The other labels name
        the document as it prints and stay."""
        from app.services.bank_register import document_name

        label = source_label(source_type)
        if (source_type or "").startswith("job_"):
            return self.terms.text(label)
        name = document_name(txn, self.doc_names) if txn is not None else None
        if name and label.startswith("Invoice"):
            return name + label[len("Invoice") :]
        return label

    def verdict(
        self, line: TransactionLine
    ) -> tuple[bool, str | None, BillLine | None]:
        """(movable, reason when not, the bill line that follows)."""
        txn = line.transaction
        source = txn.source_type or ""
        acct = line.account
        if acct is not None and acct.bank_kind:
            return False, "the bank side of the entry: reclassify its other side", None
        if line.account_id in self.control:
            return (
                False,
                f"{self.control[line.account_id]} is the document's side",
                None,
            )
        if source.endswith("_void") or txn.id in self.voided:
            return False, "voided", None
        if source in self.journal_sources or source in REGISTER_SOURCES:
            return True, None, None
        if source in BILL_SOURCES:
            bill_lines = self.bill_lines.get(txn.source_id or 0, [])
            paired = _paired_bill_line(txn, line, bill_lines)
            if paired is None:
                return (
                    False,
                    "this line's account comes from the bill's item; edit the bill",
                    None,
                )
            return True, None, paired
        label = self.label(source, txn).lower()
        article = "an" if label and label[0] in "aeiou" else "a"
        return (
            False,
            f"{article} {label}'s account comes from the document; edit the document",
            None,
        )

    def document(self, txn: Transaction) -> str | None:
        source = txn.source_type or ""
        if source in BILL_SOURCES:
            bill = self.bills.get(txn.source_id or 0)
            if bill is not None:
                return f"Bill {bill.bill_number}"
        return None

    def payee(self, txn: Transaction) -> tuple[int | None, str]:
        """(vendor id, payee name): the vendor behind a bill or expense,
        else the name the bank register reads for the entry (payees_for);
        (None, "") for a journal entry and the rest. A journal has no payee
        in the register's sense, so it stays blank here too."""
        source = txn.source_type or ""
        if source in BILL_SOURCES:
            bill = self.bills.get(txn.source_id or 0)
            vendor = self.vendors.get(bill.vendor_id) if bill is not None else None
            return (vendor.id, vendor.name) if vendor is not None else (None, "")
        if source == "expense":
            # the vendor is an expense's only linked record (its source_id);
            # the name (vendor, else the payee typed on it) comes from the
            # register's own lookup so the two columns match
            vendor = self.vendors.get(txn.source_id or 0)
            vendor_id = vendor.id if vendor is not None else None
            return vendor_id, self.payee_names.get(txn.id, "")
        if source in ("cc_charge", "bank_entry", "check"):
            return None, self.payee_names.get(txn.id, "")
        return None, ""


def _line_out(ctx: _Context, line: TransactionLine, classes: dict, jobs: dict) -> dict:
    txn = line.transaction
    movable, reason, _ = ctx.verdict(line)
    cls_id = line.class_id if line.class_id is not None else txn.class_id
    job_id = line.job_id if line.job_id is not None else txn.job_id
    debit = Decimal(line.debit or 0)
    credit = Decimal(line.credit or 0)
    vendor_id, payee = ctx.payee(txn)
    return {
        "id": line.id,
        "transaction_id": txn.id,
        "date": txn.date.isoformat(),
        "source_type": txn.source_type,
        "source_label": ctx.label(txn.source_type, txn),
        "document": ctx.document(txn),
        "reference": txn.reference,
        "vendor_id": vendor_id,
        "payee": payee,
        "description": line.description or txn.description or "",
        "debit": str(debit),
        "credit": str(credit),
        "amount": str(debit - credit),
        "class_id": cls_id,
        "class_name": classes.get(cls_id).name if classes.get(cls_id) else None,
        "class_own": line.class_id is not None,
        "job_id": job_id,
        "job_name": jobs[job_id].full_name if jobs.get(job_id) else None,
        "movable": movable,
        "reason": reason,
    }


def lines_on_account(
    db: Session,
    account_id: int,
    start_date: date,
    end_date: date,
    vendor_id: int | None = None,
    payee: str | None = None,
) -> dict:
    """The account's lines in the period, each with whether it can move;
    with ``vendor_id`` only that vendor's, with ``payee`` only those whose
    payee name contains it (case does not matter)."""
    acct = db.get(Account, account_id)
    if acct is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if start_date > end_date:
        raise HTTPException(status_code=400, detail="From is after To.")
    vendor = db.get(Vendor, vendor_id) if vendor_id is not None else None
    if vendor_id is not None and vendor is None:
        raise HTTPException(status_code=404, detail="Vendor not found")
    payee = (payee or "").strip()
    lines = (
        db.query(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            TransactionLine.account_id == account_id,
            Transaction.date >= start_date,
            Transaction.date <= end_date,
        )
        .order_by(Transaction.date, Transaction.id, TransactionLine.id)
        .all()
    )
    ctx = _Context(db, lines)
    classes = {c.id: c for c in db.query(TxnClass).all()}
    jobs = _jobs_for(db, lines)
    out = [_line_out(ctx, ln, classes, jobs) for ln in lines]
    if vendor is not None:
        # a contains match on the resolved payee, so the bank-feed spelling
        # (HOME DEPOT #4521 JOLIET IL), an IIF check memo (Home Depot —
        # lumber) and a QB report check (Check 1042 - Home Depot) all come
        # along with vendor "Home Depot", not the exact name alone. Whole
        # words only, so vendor "Ace" doesn't take "Space Coast Supply"'s.
        wanted = re.compile(
            r"(?<!\w)" + re.escape(vendor.name.strip()) + r"(?!\w)", re.IGNORECASE
        )
        out = [
            ln
            for ln in out
            if ln["vendor_id"] == vendor.id or wanted.search(ln["payee"] or "")
        ]
    if payee:
        out = [ln for ln in out if payee.casefold() in ln["payee"].casefold()]
    movable = [ln for ln in out if ln["movable"]]
    return {
        "account": _account_out(acct),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "vendor": (
            {"id": vendor.id, "name": vendor.name} if vendor is not None else None
        ),
        "payee": payee or None,
        "lines": out,
        "count": len(out),
        "movable": len(movable),
        "movable_total": str(
            sum((Decimal(ln["amount"]) for ln in movable), Decimal("0"))
        ),
    }


def _target_account(db: Session, account_id: int | None) -> Account | None:
    if account_id is None:
        return None
    acct = db.get(Account, account_id)
    if acct is None:
        raise HTTPException(
            status_code=404, detail="The account to move to was not found."
        )
    if acct.is_active is False:
        raise HTTPException(
            status_code=400,
            detail=f"{account_words(acct)} is inactive; pick an active account.",
        )
    if acct.bank_kind:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{account_words(acct)} is a bank or card account: money moves "
                "through the register, not by reclassifying."
            ),
        )
    control = _control_ids(db)
    if acct.id in control:
        raise HTTPException(
            status_code=400,
            detail=f"{control[acct.id]} is the documents' account; lines are not moved onto it.",
        )
    # what the deals' trust ledgers add up to (#1696)
    from app.services.trust import refuse_outside_a_deal

    refuse_outside_a_deal(db, [acct.id], None)
    return acct


def _target_class(db: Session, class_id: int | None) -> TxnClass | None:
    if class_id is None:
        return None
    cls = db.get(TxnClass, class_id)
    if cls is None:
        raise HTTPException(
            status_code=404, detail="The class to move to was not found."
        )
    if cls.is_archived:
        raise HTTPException(
            status_code=400,
            detail=f"The class {cls.name} is archived; pick a live one.",
        )
    return cls


def _target_job(db: Session, job_id: int | None) -> Job | None:
    if job_id is None:
        return None
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="The job to move to was not found.")
    if job.is_active is False:
        raise HTTPException(
            status_code=400,
            detail=f"The job {job.full_name} is inactive; pick an active one.",
        )
    return job


def _jobs_for(db: Session, lines: list[TransactionLine]) -> dict[int, Job]:
    """The jobs these lines are on (their own, else their entry's)."""
    ids = {ln.job_id for ln in lines if ln.job_id is not None} | {
        ln.transaction.job_id for ln in lines if ln.transaction.job_id is not None
    }
    if not ids:
        return {}
    return {j.id: j for j in db.query(Job).filter(Job.id.in_(ids)).all()}


def reclassify(
    db: Session,
    line_ids: list[int],
    *,
    account_id: int | None,
    class_id: int | None,
    clear_class: bool = False,
    job_id: int | None = None,
    clear_job: bool = False,
    cost_code_id: int | None = None,
    cost_type: str | None = None,
    dry_run: bool = True,
) -> dict:
    """Move the lines: ``account_id`` is the account they go to (None
    leaves the account), ``class_id`` the class (None leaves it,
    ``clear_class`` removes the line's own), ``job_id`` the job (None
    leaves it, ``clear_job`` takes the line off its job). ``cost_code_id``
    and ``cost_type`` (#1501) say where on its job a line's cost belongs:
    either one given sets both on each line (a blank type is the code's
    own), checked as a bill line's are; a line that is on no job after the
    move is skipped and says so. ``dry_run`` answers with the plan and
    changes nothing."""
    moves_cost = cost_code_id is not None or cost_type is not None
    if (
        account_id is None
        and class_id is None
        and not clear_class
        and job_id is None
        and not clear_job
        and not moves_cost
    ):
        raise HTTPException(
            status_code=400,
            detail="Choose an account to move the lines to, a class, or a job.",
        )
    if class_id is not None and clear_class:
        raise HTTPException(
            status_code=400, detail="Choose a class, or no class, not both."
        )
    if job_id is not None and clear_job:
        raise HTTPException(
            status_code=400, detail="Choose a job, or no job, not both."
        )
    to_account = _target_account(db, account_id)
    to_class = _target_class(db, class_id)
    to_job = _target_job(db, job_id)
    moves_job = to_job is not None or clear_job
    to_cost = None
    if moves_cost:
        from types import SimpleNamespace

        from app.services.job_costing import line_cost_type, refuse_unknown_line_costs

        refuse_unknown_line_costs(
            db, [SimpleNamespace(cost_code_id=cost_code_id, cost_type=cost_type)]
        )
        to_cost = {
            "cost_code_id": cost_code_id,
            "cost_type": line_cost_type(db, cost_code_id, cost_type),
        }
    wanted = list(dict.fromkeys(int(i) for i in line_ids))
    lines = (
        db.query(TransactionLine).filter(TransactionLine.id.in_(wanted)).all()
        if wanted
        else []
    )
    by_id = {ln.id: ln for ln in lines}
    ctx = _Context(db, lines)
    t = ctx.terms
    classes = {c.id: c for c in db.query(TxnClass).all()}
    jobs = _jobs_for(db, lines)

    moved, skipped = [], []
    for line_id in wanted:
        line = by_id.get(line_id)
        if line is None:
            skipped.append({"line_id": line_id, "reason": "not found"})
            continue
        movable, reason, bill_line = ctx.verdict(line)
        if not movable:
            skipped.append({"line_id": line_id, "reason": reason})
            continue
        txn = line.transaction
        same_account = to_account is None or to_account.id == line.account_id
        cls_now = line.class_id if line.class_id is not None else txn.class_id
        if clear_class:
            same_class = cls_now is None
        elif to_class is None:
            same_class = True
        else:
            same_class = line.class_id == to_class.id
        job_now = line.job_id if line.job_id is not None else txn.job_id
        if clear_job:
            same_job = job_now is None
        elif to_job is None:
            same_job = True
        else:
            same_job = job_now == to_job.id
        same_cost = to_cost is None or (
            line.cost_code_id == to_cost["cost_code_id"]
            and line.cost_type == to_cost["cost_type"]
        )
        if not same_cost:
            job_after = (
                None if clear_job else (to_job.id if to_job is not None else job_now)
            )
            if job_after is None:
                skipped.append(
                    {
                        "line_id": line_id,
                        "reason": (
                            f"it is on no {t('job')}; a cost code or cost "
                            f"type goes with a {t('job')}"
                        ),
                    }
                )
                continue
        if same_account and same_class and same_job and same_cost:
            skipped.append({"line_id": line_id, "reason": "already there"})
            continue
        if not same_class and clear_class and txn.class_id is not None:
            # the line would fall back to the entry's class the moment its
            # own is cleared, and report under it still (as for the job)
            header = classes.get(txn.class_id)
            skipped.append(
                {
                    "line_id": line_id,
                    "reason": (
                        f"the entry itself is on the {t('class')} "
                        f"{header.name if header else txn.class_id}; "
                        f"take the {t('class')} off the entry"
                    ),
                }
            )
            continue
        if (
            not same_cost
            and same_job
            and job_cost_billing.line_is_billed(db, line, txn)
        ):
            skipped.append(
                {
                    "line_id": line_id,
                    "reason": (
                        f"already billed to the {t('job')}'s "
                        f"{t('customer')} on an invoice"
                    ),
                }
            )
            continue
        if not same_job:
            if clear_job and txn.job_id is not None:
                header = jobs.get(txn.job_id)
                skipped.append(
                    {
                        "line_id": line_id,
                        "reason": (
                            f"the entry itself is on the {t('job')} "
                            f"{header.full_name if header else txn.job_id}; "
                            f"take the {t('job')} off the entry"
                        ),
                    }
                )
                continue
            if job_cost_billing.line_is_billed(db, line, txn):
                skipped.append(
                    {
                        "line_id": line_id,
                        # "an invoice" stays: the line was billed on an
                        # invoice, whatever the company calls its customers
                        "reason": (
                            f"already billed to the {t('job')}'s "
                            f"{t('customer')} on an invoice"
                        ),
                    }
                )
                continue
        from_account = line.account
        from_class = classes.get(cls_now)
        after_class = (
            None if clear_class else (to_class if to_class is not None else from_class)
        )
        moved.append(
            {
                "line_id": line.id,
                "transaction_id": txn.id,
                "date": txn.date.isoformat(),
                "source_label": ctx.label(txn.source_type, txn),
                "document": ctx.document(txn),
                "reference": txn.reference,
                "description": line.description or txn.description or "",
                "amount": str(Decimal(line.debit or 0) - Decimal(line.credit or 0)),
                "from_account": _account_out(from_account),
                "to_account": _account_out(
                    to_account if not same_account else from_account
                ),
                "from_class": _class_out(from_class),
                "to_class": _class_out(after_class),
                "from_job": _job_out(jobs.get(job_now)),
                "to_job": _job_out(
                    None
                    if clear_job
                    else (to_job if to_job is not None else jobs.get(job_now))
                ),
                "from_cost": {
                    "cost_code_id": line.cost_code_id,
                    "cost_type": line.cost_type,
                },
                "to_cost": (
                    to_cost
                    if not same_cost
                    else {
                        "cost_code_id": line.cost_code_id,
                        "cost_type": line.cost_type,
                    }
                ),
                "document_line_follows": bill_line is not None,
                "_line": line,
                "_bill_line": bill_line,
            }
        )

    result = {
        "dry_run": dry_run,
        "to_account": _account_out(to_account),
        "to_class": _class_out(to_class),
        "clear_class": clear_class,
        "to_job": _job_out(to_job),
        "clear_job": clear_job,
        "to_cost": to_cost,
        "count": len(moved),
        "moved": [{k: v for k, v in m.items() if not k.startswith("_")} for m in moved],
        "skipped": skipped,
    }
    if dry_run or not moved:
        return result

    # Every date once: a move into a closed period takes the password, and
    # is refused whole without it, before any line changes.
    from app.services.closing_date import check_closing_date

    for day in sorted({m["_line"].transaction.date for m in moved}):
        check_closing_date(db, day)

    # The stored balances follow the lines (#490): each moved line comes
    # off the account it leaves and goes onto the one it lands on, in each
    # account's own direction (an expense line moved onto an income account
    # reads as negative income there), applied as one atomic update per
    # account after the lines are flushed. The ledger reports read the
    # lines; the Chart of Accounts, the accounts export and the AI tools
    # read this total, and used to keep showing the old account.
    from app.services.accounting import apply_balance_deltas, natural_delta

    balance_deltas: dict = {}
    for m in moved:
        line, bill_line = m["_line"], m["_bill_line"]
        if to_account is not None and line.account_id != to_account.id:
            from_account = line.account
            balance_deltas[from_account.id] = balance_deltas.get(
                from_account.id, Decimal("0")
            ) - natural_delta(from_account, line.debit, line.credit)
            balance_deltas[to_account.id] = balance_deltas.get(
                to_account.id, Decimal("0")
            ) + natural_delta(to_account, line.debit, line.credit)
            line.account_id = to_account.id
            if bill_line is not None:
                bill_line.account_id = to_account.id
        if clear_class:
            line.class_id = None
            if bill_line is not None:
                bill_line.class_id = None
        elif to_class is not None:
            line.class_id = to_class.id
            if bill_line is not None:
                bill_line.class_id = to_class.id
        # the job reports read the line's own job, else the entry's; the
        # bill's line is what the vendor-by-job report reads, so it follows
        if moves_job:
            new_job = None if clear_job else to_job.id
            line.job_id = new_job
            if bill_line is not None:
                bill_line.job_id = new_job
        # where on the job the cost belongs (#1501); the bill's line follows
        if to_cost is not None:
            line.cost_code_id = to_cost["cost_code_id"]
            line.cost_type = to_cost["cost_type"]
            if bill_line is not None:
                bill_line.cost_code_id = to_cost["cost_code_id"]
                bill_line.cost_type = to_cost["cost_type"]
    db.flush()
    apply_balance_deltas(db, balance_deltas)

    # One event for the move, every line named, beside the change the
    # audit hook writes for each line.
    from app.services.audit import log_event

    from_accounts = sorted(
        {m["from_account"]["label"] for m in moved if m["from_account"]}
    )
    log_event(
        db,
        table_name="reclassify",
        record_id=moved[0]["line_id"],
        action="UPDATE",
        old_values={"accounts": from_accounts},
        new_values={
            "account": _account_out(to_account),
            "class": "cleared" if clear_class else _class_out(to_class),
            "job": "cleared" if clear_job else _job_out(to_job),
            **({"cost": to_cost} if to_cost is not None else {}),
            "lines": [m["line_id"] for m in moved],
            "transactions": sorted({m["transaction_id"] for m in moved}),
            "count": len(moved),
        },
        changed_fields=(["account_id"] if to_account is not None else [])
        + (["class_id"] if (to_class is not None or clear_class) else [])
        + (["job_id"] if moves_job else [])
        + (["cost_code_id", "cost_type"] if to_cost is not None else []),
        source="reclassify",
    )
    db.commit()
    return result
