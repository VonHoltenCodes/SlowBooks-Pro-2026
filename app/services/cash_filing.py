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
read then. Nothing on file is deleted. Lines a filing replaces are kept with
the basis "unread", which no reading includes."""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy import Date, bindparam, event, insert, text, update
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.transactions import (
    BASIS_CASH,
    BASIS_UNREAD,
    Transaction,
    TransactionLine,
)

log = logging.getLogger(__name__)

# Session.info: an entry was posted into a closed period in this transaction
_PENDING = "cash_lines_to_file"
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
                f"SELECT {columns} FROM sbp_cash_ledger WHERE id > {defs.LINE_ID_BASE} "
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
    stored = _on_file(db, entries)
    changed = [e for e in entries if _says(stored[e]) != _says(defined[e])]
    lines = TransactionLine.__table__
    for chunk in _chunks(changed):
        db.execute(
            update(lines)
            .where(lines.c.transaction_id.in_(chunk), lines.c.basis == BASIS_CASH)
            .values(basis=BASIS_UNREAD)
        )
    new = [
        {**ln, "transaction_id": e, "basis": BASIS_CASH}
        for e in sorted(changed)
        for ln in defined[e]
    ]
    if any(ln["account_id"] is None for ln in new):
        raise ValueError("the account for unapplied cash payments is missing")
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


def closing_date_moved(db: Session) -> None:
    """The closing date was set, moved or cleared: open the days it no longer
    covers and file the days it now does."""
    from app.services.closing_date import get_closing_date

    db.flush()
    closing = get_closing_date(db)
    entries = Transaction.__table__
    opened = update(entries).where(entries.c.cash_lines_filed.isnot(None))
    if closing is not None:
        opened = opened.where(entries.c.date > closing)
    db.execute(opened.values(cash_lines_filed=None))
    if closing is not None:
        # the accounts money on no document goes to, if this book has none yet
        from app.services.cash_basis import unapplied_expense_id, unapplied_income_id

        unapplied_income_id(db)
        unapplied_expense_id(db)
        file_closed_periods(db)


def note_posting(db: Session, txn: Transaction) -> None:
    """An entry was posted: file it with the commit when its day is closed."""
    if txn.source_type not in defs.CASH_DERIVED_SOURCES:
        return
    from app.services.closing_date import get_closing_date

    closing = get_closing_date(db)
    if closing is not None and txn.date <= closing:
        db.info[_PENDING] = True


@event.listens_for(Session, "before_commit")
def _file_before_commit(session: Session) -> None:
    # a savepoint inside the posting is too early: what the entry settles may
    # not be written yet
    if session.info.get(_PENDING) and not session.in_nested_transaction():
        session.info.pop(_PENDING)
        file_closed_periods(session)


@event.listens_for(Session, "after_rollback")
def _forget_on_rollback(session: Session) -> None:
    session.info.pop(_PENDING, None)
