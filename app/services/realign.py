"""Books an older version wrote, brought to the definitions once (#1843).

From 2.34.0 the database keeps every stored figure to its definition
(app/db_triggers.py), but only on the rows touched from then on. This sets
the rest, the first time these books are opened or as they are restored: the
amounts and status of every invoice, bill, credit memo and vendor credit,
every account's balance and every tracked item's count. The ledger, the
payments and the stock movements are what the figures are worked out from,
and are not written, but for one kind of movement.

Before 2.27.0 a starting quantity typed on a new item was stored on the item
with no stock movement. Such an item's count is right and its movements come
to less, so the movement that was never written is written here and the count
stays (2.34.1). 2.34.0 lowered the count instead: `put_back_lowered_counts`
raises it again, once, in the books 2.34.0 opened.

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
from app.models.items import InventoryMovement, Item, MovementType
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
_QUANTITY = Decimal("0.0001")
_BATCH = 1000

# The source of the movement that records a starting quantity from before
# 2.27.0. Its own word: nothing that looks a movement up by its source (a
# void, an edit, a report's cost of goods) takes it for an adjustment a
# person made or for an opening quantity with a journal entry behind it.
STARTING_QUANTITY = "starting_quantity"
# in the record: how many items the update recorded a starting quantity for.
# A record without it was written by 2.34.0, which lowered their counts.
RECORDED = "starting_quantities"
# in the record: how many of the counts 2.34.0 lowered were put back
PUT_BACK = "counts_put_back"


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


def _record_starting_quantity(
    db: Session, item_id: int, quantity: Decimal, count: Decimal, average, memo: str
) -> dict:
    """One stock movement for a starting quantity that never had one, and
    the item's count at `count`. At the item's average cost, so the average
    stays where it is, and with no journal entry: the ledger is not written.
    Its audit-log row, less the save it belongs to."""
    average = Decimal(str(average or 0)).quantize(_QUANTITY, rounding=ROUND_HALF_UP)
    values = {
        "item_id": item_id,
        "movement_type": MovementType.ADJUSTMENT,
        "quantity": quantity,
        "unit_cost": average,
        "balance_qty": count,
        "balance_avg_cost": average,
        "source_type": STARTING_QUANTITY,
        "source_id": item_id,
        "memo": memo,
    }
    made = db.execute(insert(InventoryMovement.__table__).values(**values))
    # the database added the movement to the count (app/db_triggers.py)
    db.execute(
        update(Item.__table__)
        .where(Item.__table__.c.id == item_id)
        .values(quantity_on_hand=count)
    )
    return {
        "table_name": "inventory_movements",
        "record_id": made.inserted_primary_key[0],
        "action": "INSERT",
        "new_values": {
            name: (
                value.value
                if isinstance(value, MovementType)
                else str(value) if isinstance(value, Decimal) else value
            )
            for name, value in values.items()
        },
        "source": UPDATE_SOURCE_PREFIX + __version__,
        "username": "system",
    }


def _log(db: Session, rows: list[dict]) -> None:
    for start in range(0, len(rows), _BATCH):
        db.execute(insert(AuditLog.__table__), rows[start : start + _BATCH])


def _record_starting_quantities(db: Session) -> list[dict]:
    """Every tracked item that says it holds more than its stock movements
    come to gets the difference as a movement, so its count is its
    definition without being lowered. An audit-log row for each."""
    memo = (
        "A starting quantity from before 2.27.0 that was never recorded as a "
        f"stock movement, recorded by the update to {__version__}."
    )
    short = db.execute(
        text(
            "SELECT i.id, i.quantity_on_hand, v.quantity, i.avg_cost FROM items i "
            "JOIN sbp_item_on_hand v ON v.item_id = i.id WHERE i.track_inventory "
            "AND COALESCE(i.quantity_on_hand, 0) > COALESCE(v.quantity, 0) "
            "ORDER BY i.id"
        )
    ).all()
    rows = []
    for item_id, stored, moved, average in short:
        count = Decimal(str(stored)).quantize(_QUANTITY, rounding=ROUND_HALF_UP)
        quantity = count - Decimal(str(moved or 0)).quantize(
            _QUANTITY, rounding=ROUND_HALF_UP
        )
        if quantity > 0:
            rows.append(
                _record_starting_quantity(db, item_id, quantity, count, average, memo)
            )
    return rows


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
    # first, so that no item's count is lowered by a starting quantity
    recorded = _record_starting_quantities(db)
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
    _log(db, rows)
    # after the rest: the list reads the rows above by their place
    _log(db, [{**row, "save_id": save_id} for row in recorded])
    changed = len(listed[0]) + len(listed[1])
    done = {
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": __version__,
        "changed": changed,
        "paid_with_nothing_behind": len(listed[0]),
        "items": sum(change["table"] == "items" for change in listed[1]),
        # an item made with a starting quantity before 2.27.0 had no movement
        # for it: it has one now, and its count is not among those that moved
        RECORDED: len(recorded),
        "save_id": save_id,
        "after": after,
        "seen": not changed,
    }
    db.execute(
        update(settings).where(settings.c.key == SETTING).values(value=json.dumps(done))
    )
    db.commit()
    return changed


def _found(raw) -> dict | None:
    try:
        found = json.loads(raw or "")
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


def _as_utc(when: datetime) -> datetime:
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def put_back_lowered_counts(db: Session) -> int | None:
    """Books that 2.34.0 (or one of its release candidates) brought to the
    definitions had the count of every item with a starting quantity from
    before 2.27.0 lowered by it. Each of those counts is raised again by
    what was taken, with the stock movement that was never written, once.
    None when there is nothing to do: the books have had it, were brought to
    the definitions by this version or a later one (which lowers no count),
    or have not been yet. Commits. How many counts were put back.

    Left as it is: an item deleted or no longer tracked, and one that has an
    adjustment made since. A person who saw the count fall may have entered
    it again, and putting it back as well would count the stock twice."""
    from app.services.audit import _new_save_id

    settings = Settings.__table__
    raw = db.scalar(select(settings.c.value).where(settings.c.key == SETTING))
    found = _found(raw)
    if found is None or RECORDED in found or PUT_BACK in found:
        db.rollback()
        return None
    # claimed first: of two servers opening the books, the second waits here
    # and then finds the record another one
    claimed = db.execute(
        update(settings)
        .where(settings.c.key == SETTING, settings.c.value == raw)
        .values(value=raw)
    )
    if not claimed.rowcount:
        db.rollback()
        return None
    ran = _as_utc(datetime.fromisoformat(found["at"]))
    lowered = []
    if found.get("items"):
        for row in db.execute(
            select(AuditLog.record_id, AuditLog.old_values, AuditLog.new_values)
            .where(
                AuditLog.id > found["after"],
                AuditLog.save_id == found["save_id"],
                AuditLog.table_name == "items",
            )
            .order_by(AuditLog.id)
        ):
            was = (row.old_values or {}).get("quantity_on_hand")
            now = (row.new_values or {}).get("quantity_on_hand")
            if was is not None and now is not None and Decimal(was) > Decimal(now):
                lowered.append((row.record_id, Decimal(was) - Decimal(now)))
    memo = (
        "A starting quantity from before 2.27.0 that was never recorded as a "
        f"stock movement. The update to {found['version']} lowered the count by "
        f"it; the update to {__version__} put the count back and recorded it."
    )
    items, movements = Item.__table__, InventoryMovement.__table__
    rows, adjusted, gone = [], 0, 0
    for item_id, quantity in lowered:
        item = db.execute(
            select(items.c.track_inventory, items.c.quantity_on_hand, items.c.avg_cost)
            .where(items.c.id == item_id)
            .with_for_update()
        ).first()
        if item is None or not item.track_inventory:
            gone += 1
            continue
        since = db.scalars(
            select(movements.c.created_at).where(
                movements.c.item_id == item_id,
                movements.c.movement_type == MovementType.ADJUSTMENT,
                movements.c.created_at.is_not(None),
            )
        )
        if any(_as_utc(made) >= ran for made in since):
            adjusted += 1
            continue
        count = (Decimal(str(item.quantity_on_hand or 0)) + quantity).quantize(
            _QUANTITY, rounding=ROUND_HALF_UP
        )
        rows.append(
            _record_starting_quantity(db, item_id, quantity, count, item.avg_cost, memo)
        )
    save_id = _new_save_id()
    after = db.scalar(select(func.max(AuditLog.id))) or 0
    _log(db, [{**row, "save_id": save_id} for row in rows])
    done = {
        **found,
        PUT_BACK: len(rows),
        "counts_left_adjusted": adjusted,
        "counts_left_untracked": gone,
        "put_back_version": __version__,
        "put_back_save_id": save_id,
        "put_back_after": after,
    }
    db.execute(
        update(settings).where(settings.c.key == SETTING).values(value=json.dumps(done))
    )
    db.commit()
    return len(rows)


def after_restore(db: Session) -> None:
    """The same for books just restored, so they read right without a
    restart. It never fails the restore: the next start does it again."""
    from app.services.company_startup import PUT_BACK, REALIGN, log_failure

    for name, job in (
        (REALIGN, bring_to_definition),
        (PUT_BACK, put_back_lowered_counts),
    ):
        try:
            job(db)
        except Exception as exc:
            db.rollback()
            log_failure(name, exc)


# ── reading it back ──────────────────────────────────────────────────────


def record(db: Session) -> dict | None:
    """What the update did to these books: when, which version, how many
    figures moved and how many starting quantities it recorded. None when it
    did neither or has not run."""
    found = _found(db.scalar(select(Settings.value).where(Settings.key == SETTING)))
    return found if found and (found.get("changed") or found.get(RECORDED)) else None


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


def _items(count: int) -> str:
    return f"{count:,} {'item' if count == 1 else 'items'}"


def about_items(found: dict) -> list[str]:
    """What the update did to the counts of items, in sentences: for Books
    Check and for the list. `found` is `record`'s answer."""
    said = []
    back, adjusted, gone = (
        found.get(key, 0)
        for key in (PUT_BACK, "counts_left_adjusted", "counts_left_untracked")
    )
    lowered = back + adjusted + gone
    if found.get("items", 0) > lowered:
        said.append("An item's count is now what its stock movements come to.")
    if lowered:
        said.append(
            "Before 2.27.0 a starting quantity typed on a new item was not "
            f"recorded as a stock movement, and the update to {found['version']} "
            f"lowered the count of {_items(lowered)} by it."
        )
    if back:
        said.append(
            f"The update to {found['put_back_version']} put back the count of "
            f"{_items(back)} and recorded the starting quantity as a stock "
            "movement, with no change to the average cost or the ledger."
        )
    for count, why in (
        (adjusted, "adjusted by hand since"),
        (gone, "no longer tracked, or deleted since,"),
    ):
        if count:
            one = count == 1
            said.append(
                f"{_items(count)} {why} {'was' if one else 'were'} left as "
                f"{'it is' if one else 'they are'}."
            )
    return said


def about_starting_quantities(found: dict, on: str = "") -> str:
    """The sentence for the starting quantities this update recorded, or "".
    `on`: the day it ran, when the sentence is to say it."""
    count = found.get(RECORDED, 0)
    if not count:
        return ""
    return (
        f"{_items(count)} had a starting quantity from before 2.27.0 that was "
        f"never recorded as a stock movement. The update to {found['version']} "
        f"{f'on {on} ' if on else ''}"
        f"recorded {'it' if count == 1 else 'each'} as one, with no change to the "
        "count, the average cost or the ledger."
    )


def _recorded(db: Session, save_id, after, limit: int | None = None) -> list[dict]:
    """The starting-quantity movements one save wrote, as the audit log has
    them."""
    if not save_id:
        return []
    return list(
        db.scalars(
            select(AuditLog.new_values)
            .where(
                AuditLog.id > after,
                AuditLog.save_id == save_id,
                AuditLog.table_name == "inventory_movements",
            )
            .order_by(AuditLog.id)
            .limit(limit)
        )
    )


def starting_quantities(db: Session, found: dict, limit: int) -> list[dict]:
    """The items this update recorded a starting quantity for: id, name and
    the quantity, as text. An item deleted since has no name."""
    out = []
    for values in _recorded(db, found["save_id"], found["after"], limit):
        item = db.get(Item, values["item_id"])
        out.append(
            {
                "id": item.id if item is not None else None,
                "name": item.name if item is not None else "",
                "quantity": _say("quantity_on_hand", values["quantity"]),
            }
        )
    return out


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
    # the items whose count, lowered by 2.34.0, has been put back
    back = (
        {
            values["item_id"]
            for values in _recorded(
                db, found.get("put_back_save_id"), found.get("put_back_after")
            )
        }
        if "items" in by_table
        else set()
    )

    def _left(row, column) -> bool:
        """A count 2.34.0 lowered that the put-back left as it was: the
        item has an adjustment made since, or is no longer tracked."""
        if (
            PUT_BACK not in found
            or row.table_name != "items"
            or column != "quantity_on_hand"
            or row.record_id in back
        ):
            return False
        was, now = row.old_values.get(column), row.new_values.get(column)
        return (
            was is not None
            and now is not None
            and Decimal(str(was)) > Decimal(str(now))
        )

    out = []
    for row in rows:
        _model, kind, number = _KINDS[row.table_name]
        put_back = kind == "item" and row.record_id in back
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
                        # a count that was put back says what it said, and
                        # one left as it was says what it says today
                        "now": _say(
                            column,
                            (
                                document.quantity_on_hand
                                if _left(row, column) and document is not None
                                else (
                                    row.old_values if put_back else row.new_values
                                ).get(column)
                            ),
                        ),
                        **(
                            {
                                "note": f"the update to {found['version']} lowered "
                                f"it to {_say(column, row.new_values.get(column))}, "
                                f"and the update to {found['put_back_version']} "
                                "put it back"
                            }
                            if put_back
                            else (
                                {
                                    "note": f"the update to {found['version']} "
                                    "lowered it to "
                                    f"{_say(column, row.new_values.get(column))}. "
                                    "It was adjusted by hand since or is no "
                                    "longer tracked, so the update to "
                                    f"{found['put_back_version']} left it as it is"
                                }
                                if _left(row, column)
                                else {}
                            )
                        ),
                    }
                    for column in row.changed_fields
                ],
            }
        )
    return out


def said_and_says(change: dict) -> str:
    """A change in one sentence, for a row of Books Check."""
    return " ".join(
        (
            f"{f['label']} said {f['was']}: {f['note']}."
            if f.get("note")
            else f"{f['label']} said {f['was']}, now says {f['now']}."
        )
        for f in change["figures"]
    )
