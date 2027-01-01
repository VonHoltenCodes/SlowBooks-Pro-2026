"""What a closed period reads on the cash basis (#1843, stage three).

The cash reading is worked out from the documents (`sbp_cash_ledger`,
app/db_definitions.py), so a change to an invoice changes what its payments
recognized, on the days they were paid. A closed period must not move: on and
before the closing date each payment, refund and return shows the cash-basis
lines it was filed with, as they stand, whatever is done to its documents
later. What such a change moved is recognized by the document's next
settlement after the closing date.

`transactions.cash_lines_filed` marks an entry that is held this way. It is
set, and the entry's lines written once if it has none that say the same:

- when the closing date is set or moved later, for the days it now covers;
- when an entry is posted into a closed period under the override, as the
  posting is committed;
- when a book is opened that has entries in its closed period not yet marked.

Moving the closing date back, or clearing it, takes the mark off the days it
opens: they are worked out again, and closing them again files them as they
read then. Lines a filing replaces were read by nothing; they are kept in the
audit log."""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy import (
    Date,
    and_,
    bindparam,
    event,
    exists,
    func,
    insert,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.orm import Session

from app import cash_reading
from app import db_definitions as defs
from app.models.transactions import (
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ALL,
    Transaction,
    TransactionLine,
)

log = logging.getLogger(__name__)

# Session.info: the entries posted in this transaction that settle something
_POSTED = "cash_entries_posted"
_COPIED = (
    "account_id",
    "debit",
    "credit",
    "description",
    "job_id",
    "class_id",
    "cost_code_id",
    "cost_type",
    "function",
    "recognizes_invoice_id",
    "recognizes_bill_id",
)
_CHUNK = 500


def _chunks(ids):
    ids = sorted(ids)
    for i in range(0, len(ids), _CHUNK):
        yield ids[i : i + _CHUNK]


def _reading(rows) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = defaultdict(list)
    for entry, *values in rows:
        line = dict(zip(_COPIED, values))
        line["debit"] = Decimal(str(line["debit"] or 0)).quantize(Decimal("0.01"))
        line["credit"] = Decimal(str(line["credit"] or 0)).quantize(Decimal("0.01"))
        out[entry].append(line)
    return out


def _on_file(db: Session, ids) -> dict[int, list[dict]]:
    """The cash lines on file of these entries, whichever reading is asked."""
    t = TransactionLine.__table__
    rows = []
    for chunk in _chunks(ids):
        rows += db.execute(
            t.select()
            .with_only_columns(t.c.transaction_id, *(t.c[c] for c in _COPIED))
            .where(t.c.transaction_id.in_(chunk), t.c.basis == BASIS_CASH)
            .order_by(t.c.id)
        ).all()
    return _reading(rows)


def _says(lines: list[dict]) -> Counter:
    """What a set of lines says, whatever its order, words or netting."""
    out: Counter = Counter()
    for ln in lines:
        key = tuple(ln[k] for k in ("account_id", *defs.CASH_DIMENSIONS))
        out[key] += ln["credit"] - ln["debit"]
    return Counter({k: v for k, v in out.items() if v})


def _reversals(db: Session, entries: dict[int, tuple]) -> dict[int, int]:
    """{a reversal among `entries`: the entry it reversed}."""
    from app.services.voids import DOCUMENT_KEYED_VOIDS, TRANSACTION_KEYED_VOIDS

    out = {}
    for entry, (source, source_id) in entries.items():
        if source in TRANSACTION_KEYED_VOIDS:
            out[entry] = source_id
        elif source in DOCUMENT_KEYED_VOIDS:
            document = db.get(DOCUMENT_KEYED_VOIDS[source][0], source_id)
            if document is not None and document.transaction_id:
                out[entry] = document.transaction_id
    return out


def file_closed_periods(db: Session) -> int:
    """File every entry in the closed period that is not filed yet, as the
    cash reading shows it at this moment. An entry that reverses a filed one
    takes that one's lines back as they stand. The caller commits. Returns
    how many were filed."""
    from app.services.audit import audited_bulk_delete
    from app.services.closing_date import get_closing_date

    db.flush()
    closing = get_closing_date(db)
    if closing is None:
        return 0
    entries = {
        i: (source, source_id)
        for i, source, source_id in db.query(
            Transaction.id, Transaction.source_type, Transaction.source_id
        ).filter(
            Transaction.source_type.in_(defs.CASH_DERIVED_SOURCES),
            Transaction.date <= closing,
            Transaction.cash_lines_filed.is_(None),
        )
    }
    if not entries:
        return 0
    defs.before_reading(db)
    columns = ", ".join(("transaction_id", *_COPIED))
    defined = _reading(
        db.execute(
            text(
                f"SELECT {columns} FROM {cash_reading.ledger(db)} "
                f"WHERE id > {defs.LINE_ID_BASE} "
                "AND transaction_id IN (SELECT id FROM transactions "
                "WHERE date <= :closing AND cash_lines_filed IS NULL) ORDER BY id"
            ).bindparams(bindparam("closing", closing, Date))
        )
    )
    reversed_by = {
        void: entry
        for void, entry in _reversals(db, entries).items()
        if entry not in entries
    }
    standing = _on_file(db, set(reversed_by.values()))
    for void, entry in reversed_by.items():
        defined[void] = [
            {**ln, "debit": ln["credit"], "credit": ln["debit"]}
            for ln in standing.get(entry, [])
        ]
    for entry in [e for e in entries if any(not ln["account_id"] for ln in defined[e])]:
        # the chart has no account for a line of it: it stays worked out, and
        # Books Check names it
        log.warning("The cash basis of entry %s has no account to file on", entry)
        del entries[entry]
    stored = _on_file(db, entries)
    changed = [e for e in entries if _says(stored[e]) != _says(defined[e])]
    lines = TransactionLine.__table__
    for chunk in _chunks(e for e in changed if stored[e]):
        audited_bulk_delete(
            db,
            db.query(TransactionLine)
            .filter(
                TransactionLine.transaction_id.in_(chunk),
                TransactionLine.basis == BASIS_CASH,
            )
            .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL}),
        )
    new = [
        {**ln, "transaction_id": e, "basis": BASIS_CASH}
        for e in sorted(changed)
        for ln in defined[e]
    ]
    for i in range(0, len(new), 2000):
        db.execute(insert(lines), new[i : i + 2000])
    for chunk in _chunks(entries):
        db.execute(
            update(Transaction.__table__)
            .where(Transaction.__table__.c.id.in_(chunk))
            .values(cash_lines_filed=closing)
        )
    db.expire_all()
    log.info("Cash-basis lines filed for %d entries through %s", len(entries), closing)
    return len(entries)


def closing_date_moved(db: Session) -> int:
    """The closing date was set, moved or cleared: open the days it no longer
    covers and file the days it now does. How many entries were filed."""
    from app.services.closing_date import get_closing_date

    db.flush()
    closing = get_closing_date(db)
    entries = Transaction.__table__
    opened = update(entries).where(entries.c.cash_lines_filed.isnot(None))
    if closing is not None:
        opened = opened.where(entries.c.date > closing)
    db.execute(opened.values(cash_lines_filed=None))
    return file_closed_periods(db)


def note_posting(db: Session, txn: Transaction) -> None:
    """An entry was posted: with the commit, see that the accounts its cash
    reading needs are there, and file it when its day is closed."""
    if txn.source_type in defs.CASH_DERIVED_SOURCES:
        db.info.setdefault(_POSTED, set()).add(txn.id)


def _make_accounts(db: Session, entries) -> None:
    """Unapplied Cash Payment Income, or Bill Payment Expense, made on first
    need (#1432): one of these entries is a payment with money on no document,
    or one on a document that has no lines of its own to recognize."""
    from app.models.bills import BillPayment, BillPaymentAllocation
    from app.models.payments import Payment, PaymentAllocation
    from app.services import cash_basis, ledger_applications, system_accounts

    kinds = (
        (
            system_accounts.UNAPPLIED_INCOME_ROLE,
            Payment,
            PaymentAllocation,
            PaymentAllocation.payment_id,
            PaymentAllocation.invoice_id,
            cash_basis.INVOICE_SOURCE_TYPES,
            ledger_applications.RECEIVABLE,
        ),
        (
            system_accounts.UNAPPLIED_EXPENSE_ROLE,
            BillPayment,
            BillPaymentAllocation,
            BillPaymentAllocation.bill_payment_id,
            BillPaymentAllocation.bill_id,
            cash_basis.BILL_SOURCE_TYPES,
            ledger_applications.PAYABLE,
        ),
    )
    for role, payment, allocation, paid_by, document_id, sources, side in kinds:
        if system_accounts.find(db, role) is not None:
            continue
        applied = (
            select(func.coalesce(func.sum(allocation.amount), 0))
            .where(paid_by == payment.id)
            .correlate(payment)
            .scalar_subquery()
        )
        bare = exists().where(
            paid_by == payment.id,
            ~exists().where(
                Transaction.source_type.in_(sources),
                Transaction.source_id == document_id,
            ),
        )
        # one with a part on a journal line (#1288): the definition says
        # whether anything of it is on no document
        on_ledger = exists().where(side.paid_by == payment.id)
        for chunk in _chunks(entries):
            settles_lines = db.scalars(
                select(payment.transaction_id).where(
                    payment.transaction_id.in_(chunk), on_ledger
                )
            ).all()
            if db.scalar(
                select(payment.id)
                .where(
                    payment.transaction_id.in_(chunk),
                    or_(
                        and_(payment.amount - applied > Decimal("0.004"), ~on_ledger),
                        bare,
                    ),
                )
                .limit(1)
            ) or (
                settles_lines
                and db.scalar(
                    select(defs.cash_unapplied.c.entry_id)
                    .where(defs.cash_unapplied.c.entry_id.in_(settles_lines))
                    .limit(1)
                )
            ):
                system_accounts.ensure(db, role)
                break


@event.listens_for(Session, "before_commit")
def _with_the_commit(session: Session) -> None:
    # a savepoint inside the posting is too early: what the entry settles may
    # not be written yet
    if session.info.get(_POSTED) and not session.in_nested_transaction():
        entries = session.info.pop(_POSTED)
        session.flush()
        _make_accounts(session, entries)
        file_closed_periods(session)


@event.listens_for(Session, "after_rollback")
def _forget_on_rollback(session: Session) -> None:
    session.info.pop(_POSTED, None)


def bring_up_to_date(db: Session) -> int:
    """For books just opened or restored: the marks fit the closing date, and
    the accounts the reading needs are there. Commits. How many entries were
    filed."""
    from app.models.bills import BillPayment
    from app.models.payments import Payment

    entries = [i for (i,) in db.query(Payment.transaction_id) if i]
    entries += [i for (i,) in db.query(BillPayment.transaction_id) if i]
    _make_accounts(db, entries)
    filed = closing_date_moved(db)
    db.commit()
    return filed


def catch_up_after_restore(db: Session) -> None:
    """`bring_up_to_date` for restored books, so they read right without a
    restart. It never fails the restore: the next start does it again."""
    try:
        bring_up_to_date(db)
    except Exception:
        db.rollback()
        log.exception(
            "The cash basis of the restored books could not be brought up to "
            "date; it is tried again at the next start"
        )
