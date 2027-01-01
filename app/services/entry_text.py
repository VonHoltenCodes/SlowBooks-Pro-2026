"""The words a report shows for a posting's header.

A register entry typed with a memo and no payee carries the sentinel
"Bank entry" on its header (bank_posting.bank_entry_lines) so it reopens
with the memo in Memo, not in Payee. That sentinel is a placeholder, not
the entry's words: a report or API that reads the header shows the line's
memo in its place.

QuickBooks Desktop's Transaction Detail by Account import keeps QuickBooks'
Name on the header the same way (#663), and an entry with no name (a general
journal entry, a transfer) has an empty header: it reads as its memo too.
"""

from sqlalchemy.orm import object_session

from app.services import imported_pay

BANK_ENTRY_HEADER = "Bank entry"
QB_LEDGER_SOURCE = "qb_ledger_import"


def is_bank_entry_placeholder(txn) -> bool:
    """True when the header is the no-payee sentinel of a register entry."""
    return (
        getattr(txn, "source_type", None) == "bank_entry"
        and (txn.description or "") == BANK_ENTRY_HEADER
    )


def header_text(txn, line_text: str | None = None) -> str:
    """The header's description, or the line's text in place of the
    register's no-payee sentinel or an unnamed import's empty header.

    `line_text` is the line being shown (a ledger row); without it the first
    line carrying text stands in (a whole entry, as the journal shows it).

    A reader without payroll access is given it without an employee's name
    beside labor or time-off dollars (labor_text, 2.34.1), and an imported
    paycheck without the employee's name (imported_pay, #1934).
    """
    text = _header_text(txn, line_text)
    try:
        db = object_session(txn)
    except Exception:
        db = None  # not a stored entry: nothing to ask
    return imported_pay.for_reader(db, txn, text)


def _header_text(txn, line_text: str | None = None) -> str:
    unnamed = (
        getattr(txn, "source_type", None) == QB_LEDGER_SOURCE and not txn.description
    )
    if unnamed or is_bank_entry_placeholder(txn):
        if line_text:
            return line_text
        for ln in sorted(getattr(txn, "lines", None) or [], key=lambda ln: ln.id):
            if ln.description:
                return ln.description
        return "" if unnamed else BANK_ENTRY_HEADER
    return txn.description or line_text or ""
