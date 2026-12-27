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
from app.models.transactions import Transaction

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
    defs.before_reading(db)
    keys = ", ".join(_KEY)
    sources = defs._quoted(defs.CASH_DERIVED_SOURCES)
    rows = db.execute(
        text(
            "WITH older AS (SELECT t.id FROM transactions t WHERE t.date <= :as_of "
            f"AND t.cash_lines_filed IS NULL AND t.source_type IN ({sources}) "
            "AND EXISTS (SELECT 1 FROM transaction_lines l "
            "WHERE l.transaction_id = t.id AND l.basis = 'cash')) "
            f"SELECT transaction_id, {keys}, SUM(older) AS older, SUM(now) AS now "
            f"FROM (SELECT transaction_id, {keys}, credit - debit AS older, 0 AS now "
            "FROM transaction_lines WHERE basis = 'cash' "
            "AND transaction_id IN (SELECT id FROM older) UNION ALL "
            f"SELECT transaction_id, {keys}, 0, credit - debit FROM sbp_cash_ledger "
            f"WHERE id > {defs.LINE_ID_BASE} "
            "AND transaction_id IN (SELECT id FROM older)) x "
            f"GROUP BY transaction_id, {keys} "
            "HAVING ROUND(SUM(older) - SUM(now), 2) <> 0"
        ).bindparams(bindparam("as_of", as_of, Date))
    ).all()
    if not rows:
        return []
    from app.services.voids import voided_transaction_ids

    figures: dict[int, dict] = defaultdict(dict)
    for entry, *key, older, now in rows:
        figures[entry][tuple(key)] = (_d(older), _d(now))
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
    defs.before_reading(db)
    rows = db.execute(
        text(
            "SELECT transaction_id, SUM(CASE WHEN account_id IS NULL "
            "THEN debit + credit ELSE 0 END), SUM(debit) - SUM(credit) "
            f"FROM sbp_cash_ledger WHERE id > {defs.LINE_ID_BASE} "
            "GROUP BY transaction_id HAVING ROUND(SUM(debit) - SUM(credit), 2) <> 0 "
            "OR SUM(CASE WHEN account_id IS NULL THEN 1 ELSE 0 END) > 0"
        )
    ).all()
    out = [
        (db.get(Transaction, entry), max(abs(_d(nowhere)), abs(_d(net))))
        for entry, nowhere, net in rows
    ]
    return sorted(
        ((t, a) for t, a in out if t.date <= as_of), key=lambda r: (r[0].date, r[0].id)
    )
