"""A save against a record someone else changed is refused (#1949).

On an install several people use, two people can have the same invoice,
customer or bill open. Both save, and the second save used to replace the
first with nobody told. Six records now carry a version: invoices,
estimates, bills, customers, vendors and items.

The version is a digest of what the record's edit form can write: the
columns its Update schema names and, for a document, its lines. It is the
weekly timesheet's way (a digest of the week, weekly_timesheets._snapshot)
and a setting's ETag (#828), with no column added: whatever changes one of
those fields, by whichever route, moves the version, and nothing else
does. A payment applied to an invoice moves its balance and its status,
which no edit form writes, so it does not make an open invoice form stale;
a change to a field the form would overwrite does.

A read answers the version in the record's ``version`` field. An edit
sends it back in ``If-Match``. A version that is no longer the record's is
refused with 409 and one sentence: what changed, who changed it and when,
read from the audit log the Activity panel reads. An edit that sends no
``If-Match`` is saved as it always was.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from functools import lru_cache
from typing import Optional

from fastapi import Header, HTTPException, Query
from sqlalchemy import inspect
from sqlalchemy.orm import Session

RECORD_CHANGED_CODE = "record_changed"


@dataclass(frozen=True)
class _Kind:
    word: str  # the record in a sentence, a vocabulary key
    update_schema: str  # "module:Class" of the edit route's body
    line_schema: str = ""  # and of one of its lines
    line_table: str = ""
    line_fk: str = ""
    # fields the Update schema names that another route writes and the edit
    # form does not show as its own: a payment moves an invoice's status
    skip: frozenset = frozenset()


_KINDS = {
    "invoices": _Kind(
        "invoice",
        "app.schemas.invoices:InvoiceUpdate",
        "app.schemas.invoices:InvoiceLineCreate",
        "invoice_lines",
        "invoice_id",
        skip=frozenset({"status"}),
    ),
    "estimates": _Kind(
        "estimate",
        "app.schemas.estimates:EstimateUpdate",
        "app.schemas.estimates:EstimateLineCreate",
        "estimate_lines",
        "estimate_id",
    ),
    "bills": _Kind(
        "bill",
        "app.schemas.bills:BillUpdate",
        "app.schemas.bills:BillLineCreate",
        "bill_lines",
        "bill_id",
    ),
    "customers": _Kind("customer", "app.schemas.contacts:CustomerUpdate"),
    "vendors": _Kind("vendor", "app.schemas.contacts:VendorUpdate"),
    "items": _Kind("item", "app.schemas.items:ItemUpdate"),
}


def _schema(path: str):
    from importlib import import_module

    module, name = path.split(":")
    return getattr(import_module(module), name)


def _columns(model, schema_path: str, skip=frozenset()) -> tuple[str, ...]:
    own = {a.key for a in inspect(model).column_attrs}
    fields = set(_schema(schema_path).model_fields)
    return tuple(sorted((own & fields) - set(skip)))


@lru_cache(maxsize=None)
def _fields(model) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The record's columns that count, and its lines' (empty for a record
    with no lines): what the edit route's body can write."""
    kind = _KINDS[model.__tablename__]
    head = _columns(model, kind.update_schema, kind.skip)
    if not kind.line_schema:
        return head, ()
    line_model = inspect(model).relationships["lines"].mapper.class_
    return head, _columns(line_model, kind.line_schema, {"id"})


def _plain(value):
    """A stored value as the same text whichever way it was read: 100 and
    100.00 are one figure, an enum is its value."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Enum):
        return _plain(value.value)
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value == value else "NaN"
    if isinstance(value, float):
        return _plain(Decimal(repr(value)))
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    return str(value)


def version_of(record) -> str:
    """The record's version: see the module's docstring."""
    head, line = _fields(type(record))
    body = [[_plain(getattr(record, name)) for name in head]]
    if line:
        body.append(
            [[_plain(getattr(row, name)) for name in line] for row in record.lines]
        )
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return digest[:32]


def _sent(if_match: Optional[str]) -> Optional[str]:
    """The version an ``If-Match`` header names: quoted as an ETag is, or
    bare. None for no header and for ``*`` (any version)."""
    value = (if_match or "").strip()
    if value.startswith("W/"):
        value = value[2:]
    value = value.strip().strip('"').strip()
    return None if value in ("", "*") else value


def _last_change(db: Session, record):
    """The newest audit row that moved the record's version: a change to
    one of its counted fields, or to its lines."""
    from app.models.audit import AuditLog
    from app.services.activity import _child_rows

    kind = _KINDS[record.__tablename__]
    head, _line = _fields(type(record))
    counted = set(head)
    newest = None
    rows = (
        db.query(AuditLog)
        .filter(
            AuditLog.table_name == record.__tablename__,
            AuditLog.record_id == record.id,
            AuditLog.action == "UPDATE",
        )
        .order_by(AuditLog.id.desc())
    )
    for row in rows:
        if counted & set(row.changed_fields or []):
            newest = row
            break
    if kind.line_table:
        lines = _child_rows(db, kind.line_table, kind.line_fk, record.id)
        if lines and (newest is None or lines[-1].id > newest.id):
            newest = lines[-1]
    return newest


def _noun(db: Session, record) -> str:
    from app.services.terminology import terms_from_db

    terms = terms_from_db(db)
    if record.__tablename__ == "invoices":
        from app.services.donor_documents import document_label

        # a sales receipt and a nonprofit's pledge by their own names
        return document_label(record, terms).lower()
    return terms(_KINDS[record.__tablename__].word)


def changed_sentence(noun: str, who: str = "", when: str = "") -> str:
    """The one sentence every refused stale save says."""
    by = f" by {who}" if who else ""
    on = ""
    if when:
        day, _, clock = when.partition(" ")
        on = f" on {day} at {clock}" if clock else f" on {day}"
    return (
        f"This {noun} was changed{by}{on} after you opened it. "
        "Reload it and make your change again."
    )


def refuse_if_changed(
    db: Session, record, sent: Optional[str], tz_offset: Optional[int] = None
) -> None:
    """409 when `sent`, the version the edit was made against, is no longer
    the record's. Nothing is asked of an edit that sent none."""
    if not sent:
        return
    current = version_of(record)
    if sent == current:
        return
    from app.services.activity import _Words, _utc, local_words

    who = when = ""
    stamp = None
    row = _last_change(db, record)
    if row is not None:
        who = _Words(db).who(row.username, row.source)
        stamp = _utc(row.timestamp)
        when = local_words(stamp, tz_offset)
    raise HTTPException(
        status_code=409,
        detail={
            "code": RECORD_CHANGED_CODE,
            "message": changed_sentence(_noun(db, record), who, when),
            "changed_by": who or None,
            "changed_at": stamp.isoformat() if stamp else None,
            "version": current,
        },
    )


class SaveGuard:
    """What an edit route takes to refuse a stale save (one dependency for
    every record): ``guard.check(db, record)`` once the record is read."""

    def __init__(
        self,
        if_match: Optional[str] = Header(
            None,
            alias="If-Match",
            description="The `version` the record was read with. Sent, the "
            "edit is refused (409 `record_changed`) when the record has "
            "changed since; left out, the edit is saved as it always was.",
        ),
        tz_offset: Optional[int] = Query(
            None,
            ge=-900,
            le=900,
            description="The page's clock offset (JavaScript's "
            "getTimezoneOffset), for the time in a `record_changed` refusal.",
        ),
    ):
        self.sent = _sent(if_match)
        self.tz_offset = tz_offset

    def check(self, db: Session, record) -> None:
        refuse_if_changed(db, record, self.sent, self.tz_offset)
