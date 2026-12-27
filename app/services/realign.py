"""Books an older version wrote, brought to the definitions once (#1843).

From 2.34.0 the database keeps every stored figure to its definition
(app/db_triggers.py), but only on the rows touched from then on. This sets
the rest, the first time these books are opened or as they are restored: the
amounts and status of every invoice, bill, credit memo and vendor credit,
every account's balance and every tracked item's count. The ledger, the
payments and the stock movements are what the figures are worked out from,
and are not written.

It cannot be a migration: the views are out of the way while a schema
changes, and are put back once it is this build's. So it is a start-up job
(company_startup.PASSES), and SETTING, a row in the books themselves, says
that it ran. A backup from before it has no such row and gets it again.

Each change is an audit-log row from "the system", written in the order the
list reads them: first the documents stored as paid with nothing paid or
credited on them, then the others, then what reads the same as before (an
empty amount that is now 0.00), which is on record and not listed."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.orm import Session

from app import __version__, db_definitions, db_triggers
from app.models.accounts import Account
from app.models.audit import AuditLog
from app.models.bills import Bill
from app.models.credit_memos import CreditMemo
from app.models.invoices import Invoice
from app.models.items import Item
from app.models.settings import Settings
from app.models.vendor_credits import VendorCredit
from app.services.request_context import UPDATE_SOURCE_PREFIX

SETTING = "stored_figures_aligned"

# table: (its model, what Books Check calls a row of it, the number it goes by)
_KINDS = {
    "invoices": (Invoice, "invoice", "invoice_number"),
    "bills": (Bill, "bill", "bill_number"),
    "credit_memos": (CreditMemo, "credit_memo", "memo_number"),
    "vendor_credits": (VendorCredit, "vendor_credit", "credit_number"),
    "accounts": (Account, "account", ""),
    "items": (Item, "item", "name"),
}
_WORDS = {
    "amount_paid": "Amount paid",
    "balance_due": "Balance due",
    "amount_applied": "Amount applied",
    "balance_remaining": "Balance remaining",
    "balance": "Balance",
    "quantity_on_hand": "Quantity on hand",
    "status": "Status",
}
_PLACES = {"quantity_on_hand": Decimal("0.0001")}
_CENT = Decimal("0.01")
_BATCH = 1000


def _value(table: str, column: str, raw):
    """A value read by plain SQL as the audit log holds it: money exact and
    as text, a status by the word the app uses."""
    if raw is None:
        return None
    if column == "status":
        return _KINDS[table][0].__table__.c.status.type.enum_class[raw].value
    places = _PLACES.get(column, _CENT)
    return str(Decimal(str(raw)).quantize(places, rounding=ROUND_HALF_UP))


def _bring(db: Session, dialect: str, table: str) -> list[dict]:
    """Set one table's figures; what moved, a dict per row."""
    columns, query = db_triggers.unsettled(dialect, table)
    moved = []
    for record_id, *values in db.execute(text(query)):
        stored, defined = values[: len(columns)], values[len(columns) :]
        old, new = {}, {}
        for column, was, now in zip(columns, stored, defined):
            was, now = _value(table, column, was), _value(table, column, now)
            if was != now:
                old[column], new[column] = was, now
        if new:
            moved.append({"table": table, "id": record_id, "old": old, "new": new})
    # by the same comparison, also where the two differ by less than is shown
    db.execute(text(db_triggers.settle(dialect, table, whole=True)))
    return moved


def _reads_the_same(change: dict) -> bool:
    return all(
        column != "status" and was is None and Decimal(change["new"][column]) == 0
        for column, was in change["old"].items()
    )


def _paid_with_nothing_behind_it(change: dict) -> bool:
    """Stored as paid, and with nothing paid or credited it is open again."""
    return (
        change["table"] in ("invoices", "bills")
        and change["old"].get("status") == "paid"
        and change["new"]["status"] in ("sent", "unpaid")
    )


def bring_to_definition(db: Session) -> int | None:
    """Do it, unless these books have had it (None). One transaction: a
    failure leaves the books as they were and is tried again at the next
    start. Commits. How many documents, accounts and items moved."""
    from app.services.audit import _new_save_id

    dialect = db.get_bind().dialect.name
    settings = Settings.__table__
    # claimed first: of two servers opening the books, the second waits here
    # and then finds it done
    claimed = db.execute(
        text(
            "INSERT INTO settings (key, value) VALUES (:key, '') "
            "ON CONFLICT (key) DO NOTHING"
        ),
        {"key": SETTING},
    )
    if not claimed.rowcount:
        db.rollback()
        return None
    db_definitions.before_reading(db)
    if dialect == "postgresql":
        # what a row said is read before it is set; nobody writes between
        db.execute(
            text(
                f"LOCK TABLE {', '.join(db_triggers.WHOLE)} "
                "IN SHARE ROW EXCLUSIVE MODE"
            )
        )
    listed: dict[int, list] = defaultdict(list)
    for table in db_triggers.WHOLE:
        for change in _bring(db, dialect, table):
            place = (
                2
                if _reads_the_same(change)
                else 0 if _paid_with_nothing_behind_it(change) else 1
            )
            listed[place].append(change)
    save_id = _new_save_id()
    after = db.scalar(select(func.max(AuditLog.id))) or 0
    rows = [
        {
            "table_name": change["table"],
            "record_id": change["id"],
            "action": "UPDATE",
            "old_values": change["old"],
            "new_values": change["new"],
            "changed_fields": list(change["new"]),
            "source": UPDATE_SOURCE_PREFIX + __version__,
            "username": "system",
            "save_id": save_id,
        }
        for place in (0, 1, 2)
        for change in listed[place]
    ]
    for start in range(0, len(rows), _BATCH):
        db.execute(insert(AuditLog.__table__), rows[start : start + _BATCH])
    changed = len(listed[0]) + len(listed[1])
    done = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": __version__,
        "changed": changed,
        "paid_with_nothing_behind": len(listed[0]),
        # an item made with a starting quantity before 2.27.0 has no movement
        # for it, so its count goes down here: Books Check says what to do
        "items": sum(change["table"] == "items" for change in listed[1]),
        "save_id": save_id,
        "after": after,
        "seen": not changed,
    }
    db.execute(
        update(settings).where(settings.c.key == SETTING).values(value=json.dumps(done))
    )
    db.commit()
    return changed


def after_restore(db: Session) -> None:
    """The same for books just restored, so they read right without a
    restart. It never fails the restore: the next start does it again."""
    from app.services.company_startup import REALIGN, log_failure

    try:
        bring_to_definition(db)
    except Exception as exc:
        db.rollback()
        log_failure(REALIGN, exc)


# ── reading it back ──────────────────────────────────────────────────────


def record(db: Session) -> dict | None:
    """What the update did to these books: when, which version, how many
    figures moved. None when it moved nothing or has not run."""
    raw = db.scalar(select(Settings.value).where(Settings.key == SETTING))
    try:
        found = json.loads(raw or "")
    except ValueError:
        return None
    return found if isinstance(found, dict) and found.get("changed") else None


def seen(db: Session) -> None:
    """The notice has been read: it is not shown again."""
    found = record(db)
    if found and not found["seen"]:
        db.execute(
            update(Settings.__table__)
            .where(Settings.__table__.c.key == SETTING)
            .values(value=json.dumps({**found, "seen": True}))
        )
        db.commit()


def _say(column: str, value) -> str:
    from app.services.books_check import _money

    if value is None:
        return "empty"
    if column == "status":
        return value.capitalize()
    if column == "quantity_on_hand":
        return f"{Decimal(value):,.4f}".rstrip("0").rstrip(".")
    return _money(value)


def changes(
    db: Session, found: dict, nothing_behind: bool, skip: int = 0, limit: int = 1000
) -> list[dict]:
    """What moved, a dict per document, account or item: those stored as paid
    with nothing paid or credited on them, or all the others. `found` is
    `record`'s answer."""
    from app.services.account_label import label_for
    from app.services.books_check import document_words
    from app.services.donor_documents import document_label
    from app.services.terminology import terms_from_db

    split, total = found["paid_with_nothing_behind"], found["changed"]
    start, end = (0, split) if nothing_behind else (split, total)
    start += max(skip, 0)
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.id > found["after"], AuditLog.save_id == found["save_id"])
        .order_by(AuditLog.id)
        .offset(start)
        .limit(max(min(limit, end - start), 0))
    ).all()
    by_table: dict[str, dict] = {}
    for table in {row.table_name for row in rows}:
        model = _KINDS[table][0]
        ids = [row.record_id for row in rows if row.table_name == table]
        by_table[table] = {
            r.id: r
            for at in range(0, len(ids), 500)
            for r in db.scalars(select(model).where(model.id.in_(ids[at : at + 500])))
        }
    t = terms_from_db(db)
    out = []
    for row in rows:
        _model, kind, number = _KINDS[row.table_name]
        document = by_table[row.table_name].get(row.record_id)
        if document is None:  # deleted since
            name = ""
        elif kind == "account":
            name = label_for(document, db)
        else:
            name = getattr(document, number) or ""
        out.append(
            {
                "id": row.id,
                "type": kind,
                "type_label": (
                    document_label(document, t)
                    if kind == "invoice" and document is not None
                    else t.text(document_words(kind))
                ),
                "document_id": row.record_id if document is not None else None,
                "number": name,
                "date": (
                    document.date.isoformat()
                    if getattr(document, "date", None)
                    else None
                ),
                "figures": [
                    {
                        "field": column,
                        "label": _WORDS[column],
                        "was": _say(column, row.old_values.get(column)),
                        "now": _say(column, row.new_values.get(column)),
                    }
                    for column in row.changed_fields
                ],
            }
        )
    return out


def said_and_says(change: dict) -> str:
    """A change in one sentence, for a row of Books Check."""
    return " ".join(
        f"{f['label']} said {f['was']}, now says {f['now']}." for f in change["figures"]
    )
