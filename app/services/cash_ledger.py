"""The cash reading beside the cash-basis lines older versions wrote (#1843).

The cash basis is worked out by the database (`sbp_cash_ledger`,
app/db_definitions.py). Up to 2.33 the app wrote cash-basis lines as it
posted. They are still on file and, outside a closed period, nothing reads
them. Books Check says where the two differ, which is what a person who kept
an older report would see changed, and that the reading itself holds."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, bindparam, text
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.transactions import READ_CASH, Transaction
from app.services.cash_basis import reading

CENT = Decimal("0.01")
_KEY = ("account_id", *defs.CASH_DIMENSIONS)


def _d(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT)


@dataclass
class EntryDifference:
    """One entry the lines on file and the reading say differently of.
    Amounts are credits less debits."""

    transaction: Transaction
    # (account, class, job, cost code, cost type, function): (on file, now)
    figures: dict[tuple, tuple[Decimal, Decimal]] = field(default_factory=dict)

    @property
    def amount(self) -> Decimal:
        """What moved within the entry: from where it was to where it is."""
        gaps = [now - then for then, now in self.figures.values()]
        return max(
            sum((g for g in gaps if g > 0), Decimal(0)),
            -sum((g for g in gaps if g < 0), Decimal(0)),
        )


def older_lines_differ(db: Session, as_of: date) -> list[EntryDifference]:
    """The entries with cash-basis lines from an older version that the
    reading, which does not use them, shows differently. Not a voided one: it
    and its reversal come to nothing either way."""
    keys = ", ".join(f"l.{k}" for k in _KEY)
    sums = (
        f"SELECT l.transaction_id, {keys}, SUM(l.credit - l.debit) "
        "FROM transaction_lines l JOIN transactions t ON t.id = l.transaction_id "
        "WHERE t.date <= :as_of AND t.cash_lines_filed IS NULL "
        f"AND t.source_type IN ({defs._quoted(defs.CASH_DERIVED_SOURCES)}) "
        f"AND l.basis = 'cash' GROUP BY l.transaction_id, {keys}"
    )
    query = text(sums).bindparams(bindparam("as_of", as_of, Date))
    older: dict[int, dict] = defaultdict(dict)
    for entry, *key, net in db.execute(query):
        older[entry][tuple(key)] = _d(net)
    if not older:
        return []
    now: dict[int, dict] = defaultdict(dict)
    for entry, *key, net in db.execute(query, execution_options=reading(READ_CASH)):
        if entry in older:
            now[entry][tuple(key)] = _d(net)
    figures: dict[int, dict] = {}
    for entry, then in older.items():
        both = {
            k: (then.get(k, _d(0)), now[entry].get(k, _d(0)))
            for k in {*then, *now[entry]}
        }
        apart = {k: v for k, v in both.items() if v[0] != v[1]}
        if apart:
            figures[entry] = apart
    if not figures:
        return []
    from app.services.voids import voided_transaction_ids

    voided = set()
    ids = sorted(figures)
    for i in range(0, len(ids), 500):
        voided |= voided_transaction_ids(db, ids[i : i + 500])
    out = []
    for entry, found in figures.items():
        txn = db.get(Transaction, entry)
        if entry not in voided and not txn.source_type.endswith("_void"):
            out.append(EntryDifference(txn, found))
    return sorted(out, key=lambda d: (d.transaction.date, d.transaction.id))


def held_as_filed(db: Session, as_of: date) -> int:
    """How many entries a closed period keeps as they were filed."""
    return (
        db.query(Transaction.id)
        .filter(Transaction.cash_lines_filed.isnot(None), Transaction.date <= as_of)
        .count()
    )


def does_not_hold(db: Session, as_of: date) -> list[tuple[Transaction, Decimal]]:
    """[(entry, how much)] the reading shows out of balance, or with money on
    no account: Accounts Receivable, Accounts Payable or an unapplied-cash
    account is missing from the chart."""
    rows = db.execute(
        text(
            "SELECT transaction_id, SUM(CASE WHEN account_id IS NULL "
            "THEN debit + credit ELSE 0 END), SUM(debit) - SUM(credit) "
            f"FROM transaction_lines WHERE id > {defs.LINE_ID_BASE} "
            "GROUP BY transaction_id HAVING ROUND(SUM(debit) - SUM(credit), 2) <> 0 "
            "OR SUM(CASE WHEN account_id IS NULL THEN 1 ELSE 0 END) > 0"
        ),
        execution_options=reading(READ_CASH),
    ).all()
    out = [
        (db.get(Transaction, entry), max(abs(_d(nowhere)), abs(_d(net))))
        for entry, nowhere, net in rows
    ]
    return sorted(
        ((t, a) for t, a in out if t.date <= as_of), key=lambda r: (r[0].date, r[0].id)
    )
