"""The cash basis worked out a second time, in Python (#1843).

Up to 2.34 the app wrote cash-basis lines as it posted; the functions that
did it are kept here, no longer the app's, as a second opinion on the view
that took their place (sbp_cash_ledger, app/db_definitions.py). `expected`
goes through every document of the test's books, settlement by settlement in
the order they were entered, and says what each entry recognizes. The
`cash_reading_agrees` fixture (conftest.py) sets it beside the view."""

from collections import defaultdict
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.accounts import AccountType
from app.models.bills import Bill, BillPayment, BillStatus
from app.models.credit_memos import CreditMemo, CreditMemoStatus
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.transactions import (
    BASIS_CASH,
    READ_ALL,
    Transaction,
    TransactionLine,
)
from app.models.vendor_credits import VendorCredit, VendorCreditStatus
from app.services.cash_basis import reading, unapplied_expense_id, unapplied_income_id

INVOICE_SOURCE_TYPES = ("invoice", "invoice_edit", "late_fee")
BILL_SOURCE_TYPES = ("bill", "bill_edit")
DIMENSIONS = (
    "account_id",
    "class_id",
    "job_id",
    "cost_code_id",
    "cost_type",
    "function",
)
ZERO = Decimal("0")


def _q(value) -> Decimal:
    from app.services.accounting import _q as cents

    return cents(value)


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


def _dims(line: dict) -> tuple:
    return tuple(line.get(k) for k in DIMENSIONS)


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


def _ledger_posted(db: Session, document) -> bool:
    """Whether the QuickBooks Online ledger import posted this invoice and
    that posting stands. Its lines are `both`: its income and A/R already
    count on the cash view, so a payment on it recognizes nothing more."""
    from app.services.qbo_documents import import_posting, invoice_origin

    return import_posting(db, invoice_origin(db, document)) is not None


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


def _pool(db, document, *, invoice, control_id, day, done):
    """The document's lines when a settlement of `day` (date, entry) brings
    what was settled to `done`: a late fee charged after it is not in them
    yet, unless more was settled than the rest comes to."""
    lines, total = recognition_pool(
        db, document, invoice=invoice, control_id=control_id
    )
    if not invoice or _retainage_of(document) != (0, 0):
        return lines, total
    later = [
        ln
        for fee in db.query(Transaction).filter(
            Transaction.source_type == "late_fee",
            Transaction.source_id == document.id,
        )
        if (fee.date, fee.id) > day
        for ln in document_lines_of(db, fee.id, control_id)
    ]
    if not later:
        return lines, total
    without = _merge(lines + [{**ln, "amount": -ln["amount"]} for ln in later])
    fees = document_lines(db, ("late_fee",), document.id, control_id)
    base = total - sum((ln["amount"] for ln in fees), ZERO)
    if abs(done) > abs(base):
        return lines, total
    return without, sum((ln["amount"] for ln in without), ZERO)


def document_lines_of(db, entry_id: int, control_id: int) -> list[dict]:
    return [
        {
            **{k: getattr(ln, k) for k in DIMENSIONS},
            "amount": Decimal(str(ln.credit or 0)) - Decimal(str(ln.debit or 0)),
        }
        for ln in db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == entry_id,
            TransactionLine.account_id != control_id,
        )
        .execution_options(**reading(READ_ALL))
    ]


def _on_file(db, entry_id: int) -> list[TransactionLine]:
    return (
        db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == entry_id,
            TransactionLine.basis == BASIS_CASH,
        )
        .execution_options(**reading(READ_ALL))
        .all()
    )


def expected(db) -> dict[tuple, Decimal]:
    """{(entry, account, class, job, cost code, cost type, function): credits
    less debits} of every cash-basis line the books should show for their
    payments, refunds, returns and early-payment discounts. An entry filed
    with a closed period is expected as it is on file."""
    from app.services import control_accounts, customer_refunds, returned_checks
    from app.services.currency import to_home
    from app.services.voids import voided_transaction_ids

    ar = control_accounts.find(db, "1100")
    ap = control_accounts.find(db, "2000")
    entries = {t.id: t for t in db.query(Transaction)}
    filed = {i for i, t in entries.items() if t.cash_lines_filed is not None}
    out: dict[tuple, Decimal] = defaultdict(lambda: ZERO)

    def put(entry_id: int, line: dict) -> None:
        txn = entries[entry_id]
        own = {k: line.get(k) for k in DIMENSIONS}
        own["class_id"] = own["class_id"] or txn.class_id
        own["job_id"] = own["job_id"] or txn.job_id
        out[(entry_id, *own.values())] += line["amount"]

    def balance(entry_id: int, account_id: int) -> None:
        net = sum((v for k, v in out.items() if k[0] == entry_id), ZERO)
        if net:
            put(entry_id, {"account_id": account_id, "amount": -net})

    for entry_id in filed:
        for ln in _on_file(db, entry_id):
            key = (entry_id, *(getattr(ln, k) for k in DIMENSIONS))
            out[key] += Decimal(str(ln.credit)) - Decimal(str(ln.debit))

    returned = returned_checks.live_returns(db)
    discounts = defaultdict(list)  # (is invoice, document id): entries
    for cm in db.query(CreditMemo).filter(
        CreditMemo.discount_payment_id.isnot(None),
        CreditMemo.status != CreditMemoStatus.VOID,
        CreditMemo.transaction_id.isnot(None),
    ):
        discounts[(True, cm.original_invoice_id)].append((cm.transaction_id, cm.total))
    for vc in db.query(VendorCredit).filter(
        VendorCredit.discount_bill_payment_id.isnot(None),
        VendorCredit.status != VendorCreditStatus.VOID,
        VendorCredit.transaction_id.isnot(None),
    ):
        discounts[(False, vc.original_bill_id)].append((vc.transaction_id, vc.total))

    settlements = defaultdict(list)  # (is invoice, document id): (entry, amount)
    unapplied = []  # (payment, entry, amount left, is a customer's)
    for model, is_invoice in ((Payment, True), (BillPayment, False)):
        for p in db.query(model).filter(
            model.is_voided.isnot(True), model.transaction_id.isnot(None)
        ):
            applied = defaultdict(lambda: ZERO)
            for a in p.allocations:
                document_id = a.invoice_id if is_invoice else a.bill_id
                document = db.get(Invoice if is_invoice else Bill, document_id)
                rate = document.exchange_rate or Decimal("1")
                applied[document_id] += _q(to_home(a.amount, rate))
            for document_id, amount in applied.items():
                settlements[(is_invoice, document_id)].append(
                    (p.transaction_id, amount)
                )
                if is_invoice and p.id in returned:
                    settlements[(is_invoice, document_id)].append(
                        (returned[p.id].id, -amount)
                    )
            left = _q(p.amount) - sum((_q(a.amount) for a in p.allocations), ZERO)
            # money on a journal line (#1288) whose entry counts on its own
            left -= sum(
                (
                    _q(a.amount)
                    for a in p.ledger_applications
                    if a.transaction_id not in voided_transaction_ids(db, entries)
                    and any(
                        ln.basis == "both" and ln.account_id not in (ar, ap)
                        for ln in entries[a.transaction_id].lines
                    )
                ),
                ZERO,
            )
            if left > 0:
                rate = p.exchange_rate or Decimal("1")
                unapplied.append((p, _q(to_home(left, rate)), is_invoice))

    touched: dict[int, int] = {}  # entry: the account it balances on
    for key in {*settlements, *discounts}:
        is_invoice, document_id = key
        document = db.get(Invoice if is_invoice else Bill, document_id)
        control = ar if is_invoice else ap
        sign = 1 if is_invoice else -1
        imported = is_invoice and _ledger_posted(db, document)
        events = [(e, amount, False) for e, amount in settlements[key]]
        events += [(e, _q(amount), True) for e, amount in discounts[key]]
        events.sort(key=lambda e: (e[0] not in filed, entries[e[0]].date, e[0]))
        prior: list[dict] = []
        for entry_id, amount, is_discount in events:
            link = "recognizes_invoice_id" if is_invoice else "recognizes_bill_id"
            if entry_id in filed:
                prior = _merge(
                    prior
                    + [
                        {
                            **{k: getattr(ln, k) for k in DIMENSIONS},
                            "amount": Decimal(str(ln.credit)) - Decimal(str(ln.debit)),
                        }
                        for ln in _on_file(db, entry_id)
                        if getattr(ln, link) == document_id and ln.account_id != control
                    ]
                )
                continue
            touched[entry_id] = control
            if is_discount:
                touched[entry_id] = next(
                    ln["account_id"]
                    for ln in document_lines_of(db, entry_id, control)
                    if ln["account_id"] not in (ar, ap)
                )
            if imported:
                if is_discount:
                    put(entry_id, {"account_id": control, "amount": amount})
                continue
            done = sum((p["amount"] for p in prior), ZERO) + sign * amount
            day = (entries[entry_id].date, entry_id)
            lines, total = _pool(
                db,
                document,
                invoice=is_invoice,
                control_id=control,
                day=day,
                done=done,
            )
            if total and prorate(lines, done, total):
                shares = settle(lines, total, prior, sign * amount)
            else:
                fallback = unapplied_income_id if is_invoice else unapplied_expense_id
                at = {"account_id": fallback(db), "amount": done}
                shares = _merge([at] + [{**p, "amount": -p["amount"]} for p in prior])
                if not total or not lines:
                    shares = [{**at, "amount": sign * amount}]
            if done == 0:
                shares = [{**p, "amount": -p["amount"]} for p in prior]
            for share in shares:
                put(entry_id, share)
            prior = _merge(prior + shares)

    refunds = customer_refunds.live_refunds(db, customer_refunds.PAYMENT_REFUND)
    for payment, left, is_customers in unapplied:
        account = unapplied_income_id(db) if is_customers else unapplied_expense_id(db)
        parts = [(payment.transaction_id, left if is_customers else -left)]
        if is_customers:
            if payment.id in returned:
                parts.append((returned[payment.id].id, -left))
            parts += [(r.id, -r.amount) for r in refunds if r.document_id == payment.id]
        for entry_id, amount in parts:
            if entry_id not in filed:
                touched[entry_id] = ar if is_customers else ap
                put(entry_id, {"account_id": account, "amount": amount})

    memo_refunds = customer_refunds.live_refunds(
        db, customer_refunds.CREDIT_MEMO_REFUND
    )
    by_memo = defaultdict(list)
    for r in memo_refunds:
        by_memo[r.document_id].append(r)
    for memo_id, theirs in by_memo.items():
        lines = document_lines(db, ("credit_memo",), memo_id, ar)
        total = sum((ln["amount"] for ln in lines), ZERO)
        prior = []
        for r in sorted(theirs, key=lambda r: (r.id not in filed, r.date, r.id)):
            if r.id in filed:
                shares = [
                    {
                        **{k: getattr(ln, k) for k in DIMENSIONS},
                        "amount": Decimal(str(ln.credit)) - Decimal(str(ln.debit)),
                    }
                    for ln in _on_file(db, r.id)
                    if ln.account_id != ar
                ]
            else:
                shares = settle(lines, total, prior, -r.amount)
                touched[r.id] = ar
                for share in shares:
                    put(r.id, share)
            prior = _merge(prior + shares)

    for entry_id, account_id in touched.items():
        balance(entry_id, account_id)
    return {k: v for k, v in out.items() if v}


def defined(db) -> dict[tuple, Decimal]:
    """What the view shows for the same entries, in the same terms, as
    the app reads it (cash_reading.ledger: in steps on SQLite, #1988)."""
    from sqlalchemy import text

    from app import cash_reading
    from app import db_definitions as defs

    columns = ", ".join(DIMENSIONS)
    rows = db.execute(
        text(
            f"SELECT transaction_id, {columns}, credit - debit "
            f"FROM {cash_reading.ledger(db)} l "
            f"WHERE id > {defs.LINE_ID_BASE} OR (basis = 'cash' AND EXISTS ("
            "SELECT 1 FROM transactions t WHERE t.id = l.transaction_id "
            "AND t.cash_lines_filed IS NOT NULL))"
        )
    )
    out: dict[tuple, Decimal] = defaultdict(lambda: ZERO)
    for *key, amount in rows:
        out[tuple(key)] += _q(Decimal(str(amount)))
    return {k: v for k, v in out.items() if v}
