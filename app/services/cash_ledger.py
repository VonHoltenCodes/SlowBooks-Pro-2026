"""The cash-basis lines on file beside what the cash reading's definition
says (#1843, stage three).

The definition is a view (`sbp_cash_ledger`, app/db_definitions.py): the cash
basis worked out from the documents and what settled them. Up to 2.34 the app
also wrote cash lines as it posted (cash_basis.py). These set the two side by
side, entry by entry, for Books Check and for the proof that they agree."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import db_definitions as defs
from app.models.transactions import Transaction

CENT = Decimal("0.01")
# what a line is grouped by, on the reports that group the cash reading
DIMENSIONS = ("job_id", "class_id", "cost_code_id", "cost_type", "function")


@dataclass
class EntryDifference:
    """One entry the lines on file and the definition read differently.
    Amounts are credits less debits."""

    transaction: Transaction
    # (account id, *DIMENSIONS): (on file, defined)
    figures: dict[tuple, tuple[Decimal, Decimal]] = field(default_factory=dict)

    @property
    def by_account(self) -> dict[int, tuple[Decimal, Decimal]]:
        out: dict[int, list] = defaultdict(lambda: [Decimal(0), Decimal(0)])
        for key, (stored, defined) in self.figures.items():
            out[key[0]][0] += stored
            out[key[0]][1] += defined
        return {k: (v[0], v[1]) for k, v in out.items() if v[0] != v[1]}

    @property
    def amount(self) -> Decimal:
        """What the entry moves: the larger side of the account differences,
        or of the lines' when it is only on what they are for."""
        gaps = [d - s for s, d in self.by_account.values()] or [
            d - s for s, d in self.figures.values()
        ]
        return max(
            sum((g for g in gaps if g > 0), Decimal(0)),
            -sum((g for g in gaps if g < 0), Decimal(0)),
        )


def _voided_by(db: Session) -> dict[int, int]:
    """{a reversal's entry: the entry it reversed}, where both are on one
    day: together they come to nothing, whichever way the first is read."""
    from app.services.voids import DOCUMENT_KEYED_VOIDS, TRANSACTION_KEYED_VOIDS

    derived = [s for s in defs.CASH_DERIVED_SOURCES if s.endswith("_void")]
    entries = db.query(Transaction.id, Transaction.source_type, Transaction.source_id)
    out = {}
    for txn_id, source, source_id in entries.filter(
        Transaction.source_type.in_(derived)
    ):
        if source in TRANSACTION_KEYED_VOIDS:
            out[txn_id] = source_id
        elif source in DOCUMENT_KEYED_VOIDS:
            document = db.get(DOCUMENT_KEYED_VOIDS[source][0], source_id)
            if document is not None and document.transaction_id:
                out[txn_id] = document.transaction_id
    dates = dict(
        db.query(Transaction.id, Transaction.date).filter(
            Transaction.id.in_({*out, *out.values()})
        )
    )
    return {v: e for v, e in out.items() if dates.get(v) == dates.get(e)}


def differences(db: Session, as_of: Optional[date] = None) -> list[EntryDifference]:
    """Every entry whose cash-basis lines on file are not what the definition
    says, oldest first. A voided entry is taken with its reversal."""
    defs.before_reading(db)
    keys = ", ".join(("transaction_id", "account_id", *DIMENSIONS))
    rows = db.execute(
        text(
            f"SELECT {keys}, SUM(stored) AS stored, SUM(defined) AS defined FROM ("
            f"SELECT {keys}, credit - debit AS stored, 0 AS defined "
            "FROM transaction_lines WHERE basis IN ('both', 'cash') UNION ALL "
            f"SELECT {keys}, 0, credit - debit FROM sbp_cash_ledger) x "
            f"GROUP BY {keys} HAVING ROUND(SUM(stored) - SUM(defined), 2) <> 0"
        )
    ).all()
    if not rows:
        return []
    voided = _voided_by(db)
    totals: dict = defaultdict(lambda: defaultdict(lambda: [Decimal(0), Decimal(0)]))
    for entry, *key, stored, defined in rows:
        cell = totals[voided.get(entry, entry)][tuple(key)]
        cell[0] += Decimal(str(stored)).quantize(CENT)
        cell[1] += Decimal(str(defined)).quantize(CENT)
    out = []
    for entry, cells in totals.items():
        figures = {k: (s, d) for k, (s, d) in cells.items() if s != d}
        txn = db.get(Transaction, entry) if figures else None
        if txn is not None and (as_of is None or txn.date <= as_of):
            out.append(EntryDifference(txn, figures))
    return sorted(out, key=lambda d: (d.transaction.date, d.transaction.id))
