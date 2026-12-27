# ============================================================================
# A payment applied to a journal line (#1288).
#
# A customer's payment can settle, beside invoices, a journal line on Accounts
# Receivable that names the customer: an opening balance, a finance charge, a
# receivable an import carried as an entry. A bill payment can settle one on
# Accounts Payable in an entry that names the vendor. Each such part is a row
# (PaymentLedgerApplication, BillPaymentLedgerApplication).
#
# Nothing posts: the payment's own entry relieved the control account in full.
# The row says which line that settled, and the definitions read it on both
# sides (app/db_definitions.py): the payment has that much less left, and the
# line (sbp_receivable_line, sbp_payable_line) that much less open. It counts
# while the payment stands, so voiding or returning the payment opens the line
# again without touching the row, and a second void has nothing to do.
#
# What can be applied is checked here, for every caller. An amount or a line
# that would make a balance or a cash-basis figure wrong is refused in words.
# ============================================================================

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import event, func, inspect, or_
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.bills import BillPayment, BillPaymentLedgerApplication
from app.models.payments import Payment, PaymentLedgerApplication
from app.models.transactions import (
    BASIS_ACCRUAL,
    BASIS_BOTH,
    LEDGER_BASIS_OPTION,
    READ_ALL,
    Transaction,
    TransactionLine,
)
from app.services import control_accounts
from app.services.accounting import _q
from app.services.control_journal_lines import AP_DOCUMENTS, AR_DOCUMENTS

ZERO = Decimal("0")


@dataclass(frozen=True)
class Side:
    """Receivable or payable: the same rule, in each side's words."""

    payment: Any
    row: Any
    paid_by: Any  # the row's payment column
    party: str  # the payment's column naming whose it is
    view: Any  # its open journal lines
    left: Any  # what is left of each payment
    number: str
    documents: tuple
    person: str
    account: str
    raises: str  # the side of the account that adds to what is owed


RECEIVABLE = Side(
    Payment,
    PaymentLedgerApplication,
    PaymentLedgerApplication.payment_id,
    "customer_id",
    defs.receivable_line,
    defs.payment_remaining,
    control_accounts.RECEIVABLE,
    AR_DOCUMENTS,
    "customer",
    "Accounts Receivable",
    "debit",
)
PAYABLE = Side(
    BillPayment,
    BillPaymentLedgerApplication,
    BillPaymentLedgerApplication.bill_payment_id,
    "vendor_id",
    defs.payable_line,
    defs.bill_payment_remaining,
    control_accounts.PAYABLE,
    AP_DOCUMENTS,
    "vendor",
    "Accounts Payable",
    "credit",
)
SIDES = (RECEIVABLE, PAYABLE)


def side_of(payment) -> Side:
    return RECEIVABLE if isinstance(payment, Payment) else PAYABLE


def _refuse(detail: str, status: int = 400):
    raise HTTPException(status_code=status, detail=detail)


def entry_name(txn: Transaction) -> str:
    """The entry as a person finds it: its reference, else its number here,
    and its date."""
    from app.services.bank_register import date_text

    named = txn.reference or f"#{txn.id}"
    return f"journal entry {named} of {date_text(txn.date)}"


# ── applying ─────────────────────────────────────────────────────────────


def asked_total(applications) -> Decimal:
    return _q(sum((Decimal(str(a.amount)) for a in applications or ()), ZERO))


def refuse_over_amount(amount, on_documents, applications) -> None:
    """The invoices or bills and the journal lines together come to no more
    than the payment."""
    asked = asked_total(applications)
    spare = _q(amount) - _q(on_documents)
    if asked > spare:
        _refuse(
            f"${asked:,.2f} is applied to journal entries, and only ${spare:,.2f} of "
            "this payment is left for them. Lower one of the amounts, or make the "
            "payment larger."
        )


def refuse_not_positive(applications) -> None:
    if any(_q(a.amount) <= 0 for a in applications or ()):
        _refuse("Amounts applied to a journal line must be positive.")


def apply(db: Session, payment, applications) -> None:
    """Record that `payment` settles these journal lines, each {the line, the
    amount}. The caller has checked that they fit in what is left of the
    payment. All or none: a refusal leaves nothing, with the request's own
    transaction."""
    if not applications:
        return
    side = side_of(payment)
    refuse_not_positive(applications)
    _refuse_foreign(db, payment)
    wanted: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for a in applications:
        wanted[a.transaction_line_id] += _q(a.amount)
    for line_id, amount in wanted.items():
        _refuse_unfit(db, side, payment, line_id, amount)
        db.add(
            side.row(
                **{side.paid_by.key: payment.id},
                transaction_line_id=line_id,
                amount=amount,
            )
        )
        db.flush()
    db.expire(payment, ["ledger_applications"])


def _refuse_foreign(db: Session, payment) -> None:
    from app.services.currency import document_currency, home_currency

    home, currency = home_currency(db), document_currency(payment, db)
    if currency != home:
        _refuse(
            f"This payment is in {currency}. A journal entry is in {home}, so only "
            f"a payment in {home} can be applied to one."
        )


def _refuse_unfit(db: Session, side: Side, payment, line_id: int, amount) -> None:
    """Refuse a line this payment can't settle, saying why and what to do."""
    everything = {LEDGER_BASIS_OPTION: READ_ALL}
    line = (
        db.query(TransactionLine)
        .filter(TransactionLine.id == line_id)
        .execution_options(**everything)
        .first()
    )
    if line is None:
        _refuse(f"Journal line {line_id} not found", 404)
    # held for the read-check-write: two payments at once must not both
    # settle the same line, nor one settle it while the entry is voided
    from app.services.customer_refunds import claim

    claim(
        db,
        Transaction,
        line.transaction_id,
        "Another change to that journal entry is being saved; try again in a moment.",
        column="is_adjusting",
    )
    txn = (
        db.query(Transaction)
        .filter(Transaction.id == line.transaction_id)
        .with_for_update()
        .one()
    )
    name = entry_name(txn)
    control = control_accounts.find(db, side.number)
    if control is None or line.account_id != control:
        _refuse(
            f"That line of {name} is not on {side.account}, so a payment can't be "
            "applied to it."
        )
    from app.services.control_journal_lines import is_document

    if is_document(txn, side.documents):
        documents = "invoice" if side is RECEIVABLE else "bill"
        _refuse(
            f"That line of {name} was posted by a document, not by a journal entry. "
            f"Apply the payment to the {documents} itself."
        )
    lines = (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id == txn.id)
        .execution_options(**everything)
        .all()
    )
    _refuse_uncountable(db, name, lines)

    party = line.customer_id if side is RECEIVABLE else txn.vendor_id
    if party is None:
        where = "that line" if side is RECEIVABLE else "the entry"
        _refuse(
            f"{name[0].upper()}{name[1:]} names no {side.person}. Edit it and choose "
            f"the {side.person} on {where}, then apply the payment."
        )
    if party != getattr(payment, side.party):
        _refuse(
            f"That line of {name} names a different {side.person} from the payment."
        )

    defs.before_reading(db)
    view = side.view.c
    found = db.query(view.amount, view.remaining).filter(
        view.transaction_line_id == line_id
    )
    row = found.one_or_none()
    if row is None:
        _refuse(f"{name[0].upper()}{name[1:]} is void.")
    if row.amount <= 0:
        _refuse(
            f"That line of {name} is a credit the {side.person} holds, not an amount "
            f"owed. A payment is applied to a {side.raises} on {side.account}."
            if side is RECEIVABLE
            else f"That line of {name} lowers what is owed to the vendor. A payment "
            f"is applied to a {side.raises} on {side.account}."
        )
    # an entry that raises and lowers what one party owes stands for its net,
    # as the agings read it
    net = db.query(func.sum(view.remaining)).filter(
        view.transaction_id == txn.id, view[side.party] == party
    )
    left = max(min(_q(row.remaining), _q(net.scalar() or 0)), ZERO)
    if amount > left:
        _refuse(f"${amount:,.2f} is more than the ${left:,.2f} still open on {name}.")

    posted = (
        db.get(Transaction, payment.transaction_id) if payment.transaction_id else None
    )
    if posted is not None and posted.cash_lines_filed is not None:
        _refuse(
            "This payment is in a closed period, and its cash-basis figures were "
            "filed with the money counted as not applied. To apply it to a journal "
            "entry, move the closing date to before the payment, apply it, and "
            "close the period again."
        )


def _refuse_uncountable(db: Session, name: str, lines) -> None:
    """Refuse an entry whose cash-basis figures would come out wrong.

    An entry on both bases counts its income or cost on its own date, so money
    applied to it is counted once. One on the accrual basis only that posts no
    income or cost (an opening balance) counts nothing on the cash basis, and
    the money received stays what it was there: income or cost on no document.
    These two can't be told:

    - one on the accrual basis only that does post income or cost, or one of
      mixed bases: a payment has no share of it to recognize;
    - one that both moves a balance between customers or vendors and posts
      other accounts: what a payment on it settles is partly one and partly
      the other, and the entry does not say how much of each."""
    from app.models.accounts import Account, AccountType

    bases = {ln.basis for ln in lines}
    if bases != {BASIS_BOTH}:
        earned = (
            db.query(Account.id)
            .filter(
                Account.id.in_({ln.account_id for ln in lines}),
                Account.account_type.in_(
                    (AccountType.INCOME, AccountType.EXPENSE, AccountType.COGS)
                ),
            )
            .first()
        )
        if bases != {BASIS_ACCRUAL} or earned:
            _refuse(
                f"{name[0].upper()}{name[1:]} posts income or cost that counts on "
                "one accounting basis only, so a payment applied to it would be "
                "wrong on the cash basis. Make the entry count on both bases, or "
                "leave the payment as a credit."
            )
    controls = {
        control_accounts.find(db, control_accounts.RECEIVABLE),
        control_accounts.find(db, control_accounts.PAYABLE),
    }
    on_control = [ln for ln in lines if ln.account_id in controls]
    if len(on_control) == len(lines):
        return  # only moves a balance: counts nothing itself
    if any((ln.debit or 0) > 0 for ln in on_control) and any(
        (ln.credit or 0) > 0 for ln in on_control
    ):
        _refuse(
            f"{name[0].upper()}{name[1:]} moves a balance on Accounts Receivable or "
            "Payable and posts other accounts too, so what a payment settles of it "
            "can't be told on the cash basis. Enter it as two journal entries, one "
            "for each, and apply the payment to the one it pays."
        )


# ── reading ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Application:
    """One application as the screens show it."""

    id: int
    payment_id: int
    transaction_line_id: int
    transaction_id: int
    date: date
    reference: Optional[str]
    description: Optional[str]
    amount: Decimal


def applied_by(
    db: Session, side: Side, payment_ids: Optional[Iterable[int]] = None
) -> dict[int, list]:
    """{payment id: its applications}, of these payments (None: of every
    one); a void payment's too, as the record of what it paid."""
    q = (
        db.query(side.row, TransactionLine, Transaction)
        .join(TransactionLine, TransactionLine.id == side.row.transaction_line_id)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .order_by(side.row.id)
    )
    if payment_ids is None:
        parts = [q]
    else:
        parts = [
            q.filter(side.paid_by.in_(chunk))
            for chunk in _chunks(sorted({int(i) for i in payment_ids}))
        ]
    out: dict[int, list] = {}
    for part in parts:
        for row, line, txn in part:
            payment_id = getattr(row, side.paid_by.key)
            out.setdefault(payment_id, []).append(
                Application(
                    row.id,
                    payment_id,
                    line.id,
                    txn.id,
                    txn.date,
                    txn.reference or None,
                    line.description or txn.description or None,
                    _q(row.amount),
                )
            )
    return out


def of_payment(db: Session, payment) -> list[Application]:
    return applied_by(db, side_of(payment), [payment.id]).get(payment.id, [])


def unapplied(db: Session, payment_ids: Iterable[int]) -> dict[int, Decimal]:
    """{payment id: what is left of it} by its definition
    (sbp_payment_remaining), of these customer payments."""
    left = defs.payment_remaining.c
    defs.before_reading(db)
    out = {}
    for chunk in _chunks(sorted({int(i) for i in payment_ids})):
        for pid, amount in db.query(left.payment_id, left.unapplied).filter(
            left.payment_id.in_(chunk)
        ):
            out[pid] = _q(amount)
    return out


def _standing_rows(db: Session, side: Side, as_of: Optional[date]):
    """The applications that counted at the end of `as_of` (None: today):
    their payment stood and had been made, and the bank had not returned it
    yet. Joined to the line they settle and its entry."""
    q = (
        db.query(side.row)
        .join(side.payment, side.payment.id == side.paid_by)
        .join(TransactionLine, TransactionLine.id == side.row.transaction_line_id)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            or_(side.payment.is_voided.is_(False), side.payment.is_voided.is_(None))
        )
    )
    if as_of is not None:
        q = q.filter(side.payment.date <= as_of, Transaction.date <= as_of)
    if side is RECEIVABLE:
        from app.services.returned_checks import return_dates

        back = [
            pid
            for pid, day in return_dates(db).items()
            if as_of is None or day <= as_of
        ]
        if back:
            q = q.filter(side.payment.id.notin_(back))
    return q


def paid_by_payment(db: Session, side: Side, as_of: date) -> dict[int, Decimal]:
    """{payment id: what of it was on journal lines dated by then}: money on
    a line dated later was still the party's credit."""
    from app.services.voids import voided_transaction_ids

    rows = (
        _standing_rows(db, side, as_of)
        .with_entities(side.paid_by, Transaction.id, side.row.amount)
        .all()
    )
    void = voided_transaction_ids(db, {tid for _p, tid, _a in rows}) if rows else ()
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for payment_id, tid, amount in rows:
        if tid not in void:
            out[payment_id] += _q(amount)
    return dict(out)


def settled_by_entry(
    db: Session, side: Side, as_of: Optional[date]
) -> dict[tuple[int, int], Decimal]:
    """{(entry, customer or vendor): what payments had settled of it}."""
    party = TransactionLine.customer_id if side is RECEIVABLE else Transaction.vendor_id
    return {
        (tid, who): _q(amount)
        for tid, who, amount in _standing_rows(db, side, as_of)
        .with_entities(Transaction.id, party, func.sum(side.row.amount))
        .group_by(Transaction.id, party)
    }


# ── the entry a payment is applied to ────────────────────────────────────


def _standing_on(db: Session, side: Side, line_ids: list[int]):
    """(payment, row) of the standing payments applied to these lines."""
    if not line_ids:
        return []
    return [
        (p, row)
        for p, row in db.query(side.payment, side.row)
        .join(side.row, side.paid_by == side.payment.id)
        .filter(side.row.transaction_line_id.in_(line_ids))
        .order_by(side.payment.id)
        if not p.is_voided
    ]


def _line_ids(db: Session, transaction_id: int) -> list[int]:
    return [
        i
        for (i,) in db.query(TransactionLine.id)
        .filter(TransactionLine.transaction_id == transaction_id)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL})
    ]


def _payments_named(found) -> str:
    from app.services.bank_register import date_text

    seen = {}
    for p, _row in found:
        seen[(type(p).__name__, p.id)] = f"{date_text(p.date)} for ${_q(p.amount):,.2f}"
    return ", ".join(seen.values())


def refuse_while_applied(db: Session, transaction_id: int, doing: str) -> None:
    """An entry a payment settles is not voided or changed under it: the
    payment would be on nothing, and its money a credit nobody asked for."""
    line_ids = _line_ids(db, transaction_id)
    for side in SIDES:
        found = _standing_on(db, side, line_ids)
        if found:
            what = "payment" if side is RECEIVABLE else "bill payment"
            _refuse(
                f"This entry can't be {doing}: a {what} is applied to it (dated "
                f"{_payments_named(found)}). Void the {what} first, or change it so "
                "it is no longer applied here."
            )


def refuse_void_while_applied(db: Session, source_type, source_id) -> None:
    """The same, for the void entry about to be posted: whatever voids an
    entry comes through here (accounting.create_journal_entry)."""
    from app.services.voids import DOCUMENT_KEYED_VOIDS, TRANSACTION_KEYED_VOIDS

    if source_id is None or not (source_type or "").endswith("_void"):
        return
    entry = None
    if source_type in TRANSACTION_KEYED_VOIDS:
        entry = source_id
    elif source_type in DOCUMENT_KEYED_VOIDS:
        model, _id, _txn = DOCUMENT_KEYED_VOIDS[source_type]
        document = db.get(model, source_id)
        entry = document.transaction_id if document is not None else None
    if entry is not None:
        refuse_while_applied(db, entry, "voided")


@contextmanager
def carried_to_new_lines(db: Session, transaction_id: int):
    """Rewriting an entry in place replaces its lines. While open, the
    applications to them are held; on the way out each goes to the new line
    that is the same (account, amount and customer or vendor). A standing
    payment's line that is gone refuses the edit; a void payment's record of
    a line that is gone goes with it."""
    line_ids = _line_ids(db, transaction_id)
    held = []
    for side in SIDES:
        rows = (
            db.query(side.row, TransactionLine)
            .join(TransactionLine, TransactionLine.id == side.row.transaction_line_id)
            .filter(side.row.transaction_line_id.in_(line_ids))
            .order_by(side.row.id)
            .all()
        )
        for row, line in rows:
            held.append((side, row, _identity(side, line)))
    if not held:
        yield
        return
    standing = [
        (side, getattr(row, side.paid_by.key), row.amount, same, row.created_at)
        for side, row, same in held
    ]
    for _side, row, _same in held:
        db.delete(row)
    db.flush()
    yield
    db.flush()
    lines = (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id == transaction_id)
        .order_by(TransactionLine.id)
        .all()
    )
    for side, payment_id, amount, same, made in standing:
        line = next((ln for ln in lines if _identity(side, ln) == same), None)
        payment = db.get(side.payment, payment_id)
        if line is None:
            if payment.is_voided:
                continue
            _refuse_changed(side, payment)
        db.add(
            side.row(
                **{side.paid_by.key: payment_id},
                transaction_line_id=line.id,
                amount=amount,
                created_at=made,
            )
        )
        db.expire(payment, ["ledger_applications"])
    db.flush()
    for side, payment_id, *_rest in standing:
        payment = db.get(side.payment, payment_id)
        if not payment.is_voided:
            _refuse_if_no_longer_fits(db, side, payment, transaction_id)


def _identity(side: Side, line) -> tuple:
    who = line.customer_id if side is RECEIVABLE else line.transaction.vendor_id
    return (line.account_id, _q(line.debit or 0), _q(line.credit or 0), who)


def _refuse_changed(side: Side, payment) -> None:
    what = "payment" if side is RECEIVABLE else "bill payment"
    _refuse(
        f"A {what} is applied to this entry's {side.account} line (dated "
        f"{_payments_named([(payment, None)])}), so the line's amount and "
        f"{side.person} can't change. Void the {what} first, or change it so it is "
        "no longer applied here."
    )


def _refuse_if_no_longer_fits(db, side: Side, payment, transaction_id: int) -> None:
    """The rest of the entry changed under a payment: it must still be one a
    payment can be applied to, with as much open."""
    txn = db.get(Transaction, transaction_id)
    lines = (
        db.query(TransactionLine)
        .filter(TransactionLine.transaction_id == transaction_id)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL})
        .all()
    )
    _refuse_uncountable(db, entry_name(txn), lines)
    view = side.view.c
    party = getattr(payment, side.party)
    defs.before_reading(db)
    left = (
        db.query(func.sum(view.remaining))
        .filter(view.transaction_id == transaction_id, view[side.party] == party)
        .scalar()
    )
    if _q(left or 0) < 0:
        _refuse_changed(side, payment)


_LINE_FIELDS = ("account_id", "debit", "credit", "customer_id")


def _differs(row, fields) -> bool:
    attrs = inspect(row).attrs
    for name in fields:
        history = attrs[name].history
        if history.added and (
            not history.deleted or history.deleted[0] != history.added[0]
        ):
            return True
    return False


@event.listens_for(Session, "before_flush")
def _as_the_payment_found_it(session: Session, _context, _instances) -> None:
    """Whatever edits an entry, the line a standing payment is applied to
    keeps its account, its amount and its customer or vendor. A line that is
    deleted takes a void payment's record of it along."""
    lines, entries, gone = [], [], []
    for row in session.dirty:
        if isinstance(row, TransactionLine):
            if _differs(row, _LINE_FIELDS):
                lines.append(row.id)
        elif isinstance(row, Transaction):
            if _differs(row, ("vendor_id",)):
                entries.append(row.id)
    for row in session.deleted:
        if isinstance(row, TransactionLine):
            gone.append(row.id)
    if not (lines or entries or gone):
        return
    with session.no_autoflush:
        for side in SIDES:
            q = session.query(side.payment, side.row).join(
                side.row, side.paid_by == side.payment.id
            )
            for chunk in _chunks([*lines, *gone]):
                for payment, row in q.filter(side.row.transaction_line_id.in_(chunk)):
                    if row in session.deleted:
                        continue
                    if not payment.is_voided:
                        _refuse_changed(side, payment)
                    if row.transaction_line_id in gone:
                        session.delete(row)
            if side is PAYABLE:
                for chunk in _chunks(entries):
                    named = q.join(
                        TransactionLine,
                        TransactionLine.id == side.row.transaction_line_id,
                    ).filter(TransactionLine.transaction_id.in_(chunk))
                    for payment, row in named:
                        if not payment.is_voided and row not in session.deleted:
                            _refuse_changed(side, payment)


def _chunks(ids: list, size: int = 500):
    return [ids[i : i + size] for i in range(0, len(ids), size)]
