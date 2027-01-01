"""Paychecks a QuickBooks Desktop ledger import brought in, and what of
them a reader without payroll access is given (#1934).

The Transaction Detail by Account import (qb_ledger_import) posts each
paycheck as a journal entry: the employee's name on the header and on the
lines, the wages, withholding and net pay as the amounts. Pay is an
administrator's to read (labor_text, 2.34.1), so a reader without payroll
access is given such an entry and its amounts without the name: the header
and each line's text read as QuickBooks' own word for the entry,
"Paycheck". A line's memo is withheld whole, because nothing says which of
its words are the employee's.

An entry is pay by what the import stored, never by its accounts or
amounts: its ``source_type`` is the import's and its ``source_kind`` is
QuickBooks' Type, one of ``PAY_KINDS``. The void of one (a ``manual_void``
whose ``source_id`` is the entry) copied the name, so it is pay too. A
"Liability Check" pays an agency and is not among them.

Nothing stored is changed: the text is replaced as it is read, so a file
imported before this rule is covered by it. Who is reading is the stamp
labor_text keeps on the request's Session.
"""

from __future__ import annotations

from sqlalchemy import exists, func, select
from sqlalchemy.orm import aliased, object_session

from app.services import labor_text

SOURCE_TYPE = "qb_ledger_import"
VOID_SOURCE = "manual_void"
# QuickBooks Desktop's Type for an entry that is one employee's pay, lower
# case: a paycheck (either spelling) and a year-to-date pay adjustment.
PAY_KINDS = frozenset({"paycheck", "paycheque", "ytd adjust"})
# On a request's Session.info: the entries that are pay, read once for the
# audit log's rows.
_WORDS_KEY = "imported_pay_words"


def _kind(txn) -> str:
    return (getattr(txn, "source_kind", None) or "").strip()


def _own(txn) -> bool:
    return (
        getattr(txn, "source_type", None) == SOURCE_TYPE
        and _kind(txn).lower() in PAY_KINDS
    )


def _voided(txn):
    """The imported paycheck this entry is the void of, or None."""
    if getattr(txn, "source_type", None) != VOID_SOURCE or not txn.source_id:
        return None
    try:
        db = object_session(txn)
    except Exception:
        db = None
    if db is None:
        return None
    original = db.get(type(txn), txn.source_id)
    return original if original is not None and _own(original) else None


def is_pay(txn) -> bool:
    """Whether the entry is an imported paycheck or the void of one."""
    return txn is not None and (_own(txn) or _voided(txn) is not None)


def unnamed(txn) -> str:
    """The words that stand in for an imported paycheck's name and memos:
    QuickBooks' own Type, "VOID: " before it on a void. "" when the entry
    is not pay."""
    if txn is None:
        return ""
    if _own(txn):
        return _kind(txn)
    original = _voided(txn)
    return f"VOID: {_kind(original)}" if original is not None else ""


def without_name(txn, text):
    """The text of an entry or of one of its lines as a reader without
    payroll access is given it: the stand-in words on an imported paycheck,
    labor_text's reading of anything else. Empty text stays empty."""
    if text and isinstance(text, str):
        word = unnamed(txn)
        if word:
            return word
    return labor_text.without_pay(text)


def for_reader(db, txn, text):
    """The text as this Session's reader is given it."""
    return without_name(txn, text) if labor_text.withheld_from(db) else text


def _is_own(model):
    return (model.source_type == SOURCE_TYPE) & func.lower(
        func.trim(func.coalesce(model.source_kind, ""))
    ).in_(PAY_KINDS)


def is_pay_clause(model):
    """``is_pay`` as a condition on the Transaction model, for a query."""
    original = aliased(model)
    void_of_one = (model.source_type == VOID_SOURCE) & exists(
        select(original.id).where(original.id == model.source_id, _is_own(original))
    )
    return _is_own(model) | void_of_one


def words_by_id(session) -> dict:
    """Every entry that is pay, its id to the words that stand in for its
    name (``unnamed``), read once per Session: the audit log's rows are
    read through it, a row at a time."""
    words = session.info.get(_WORDS_KEY)
    if words is None:
        from app.models.transactions import Transaction

        rows = (
            session.connection()
            .execute(
                select(
                    Transaction.id,
                    Transaction.source_type,
                    Transaction.source_kind,
                    Transaction.source_id,
                ).where(is_pay_clause(Transaction))
            )
            .all()
        )
        kinds = {
            r.id: (r.source_kind or "").strip()
            for r in rows
            if r.source_type == SOURCE_TYPE
        }
        words = {
            r.id: (
                kinds[r.id]
                if r.id in kinds
                else f"VOID: {kinds.get(r.source_id, '')}".strip()
            )
            for r in rows
        }
        session.info[_WORDS_KEY] = words
    return words
