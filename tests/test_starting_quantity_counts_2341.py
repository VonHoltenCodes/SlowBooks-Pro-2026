"""An item's count is not lowered by a starting quantity (2.34.1).

Before 2.27.0 a starting quantity typed on a new item was stored on the item
with no stock movement. 2.34.0 made the count what the movements come to, and
so lowered it on an item whose count was right. The update now writes the
movement that was never written and leaves the count, and books 2.34.0 has
already opened get the lowered counts back, once."""

import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
import sqlalchemy as sa

from app import __version__
from app.models.audit import AuditLog
from app.models.items import InventoryMovement, Item, MovementType
from app.models.settings import Settings
from app.models.transactions import Transaction, TransactionLine
from app.services import company_startup, realign
from app.services.books_check import books_check
from app.services.inventory_service import current_valuation, record_adjustment
from tests.older_books import triggers_off
from tests.test_realign_at_upgrade_1843 import _older as _older_books
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

D = Decimal


def _item(client, seed_accounts, name, tracked=True):
    r = client.post(
        "/api/items",
        json={
            "name": name,
            "item_type": "product",
            "rate": "5.00",
            "cost": "0",
            "track_inventory": tracked,
            "quantity_on_hand": "0",
            "asset_account_id": seed_accounts["1300"].id,
            "is_taxable": False,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _older(db, item, start, cost, sold=D("0"), out_first=False):
    """As a version before 2.34.0 left it: `start` typed on the item with no
    movement, then given its cost by a pair of adjustments (in at cost, out
    at nothing, in either order), then `sold` out."""
    item.quantity_on_hand = start
    db.flush()
    steps = [(start, cost), (-start, D("0"))]
    if out_first:
        steps.reverse()
    steps += [(-sold, None)] if sold else []
    for delta, unit in steps:
        before = D(str(item.quantity_on_hand))
        record_adjustment(db, item, delta, unit_cost=unit, memo="by an older version")
        item.quantity_on_hand = before + delta
        db.flush()


def _three(client, db, seed_accounts):
    """Tissue: 20 on the shelf. Oil: 10, of which 8 went out since, so its
    movements come to less than nothing. Powder: 6, taken out before it was
    put in. Each is worth its count at its cost, and the ledger says so."""
    ids = [_item(client, seed_accounts, n) for n in ("Tissue", "Oil", "Powder")]
    with triggers_off(db):
        _older(db, db.get(Item, ids[0]), D("20"), D("0.55"))
        _older(db, db.get(Item, ids[1]), D("10"), D("2.00"), sold=D("8"))
        _older(db, db.get(Item, ids[2]), D("6"), D("1.10"), out_first=True)
    db.commit()
    # they were written long before the update ran
    db.execute(
        sa.update(InventoryMovement.__table__).values(
            created_at=datetime.now(timezone.utc) - timedelta(days=30)
        )
    )
    db.query(Settings).filter(Settings.key == realign.SETTING).delete()
    db.commit()
    return ids


def _state(db, item_id):
    """(count, average cost, what the movements come to)"""
    db.expire_all()
    item = db.get(Item, item_id)
    moved = sum(
        (
            D(str(m.quantity))
            for m in db.query(InventoryMovement).filter_by(item_id=item_id)
        ),
        D("0"),
    )
    return D(str(item.quantity_on_hand)), D(str(item.avg_cost)), moved


def _ledger(db):
    return [
        tuple(row)
        for table in (Transaction.__table__, TransactionLine.__table__)
        for row in db.execute(sa.select(table).order_by(table.c.id))
    ]


def _valuation(db):
    db.expire_all()
    found = current_valuation(db)
    return found["total_value"], found["ledger_balance"]


def _rows(db):
    return {r["key"]: r for r in books_check(db, date.today())["rows"]}


def _record(db):
    return json.loads(
        db.scalar(sa.select(Settings.value).where(Settings.key == realign.SETTING))
    )


def _as_2_34_0_did(db, monkeypatch):
    """Bring the books to the definitions as 2.34.0 did: every count is set
    to what the movements come to, and the record has no word of starting
    quantities."""
    with monkeypatch.context() as patched:
        patched.setattr(realign, "_record_starting_quantities", lambda db: [])
        changed = realign.bring_to_definition(db)
    found = _record(db)
    del found[realign.RECORDED]
    db.execute(
        sa.update(Settings.__table__)
        .where(Settings.__table__.c.key == realign.SETTING)
        .values(value=json.dumps(found))
    )
    db.commit()
    return changed


def _starting(db):
    return (
        db.query(InventoryMovement)
        .filter_by(source_type=realign.STARTING_QUANTITY)
        .order_by(InventoryMovement.id)
        .all()
    )


# ── books not yet brought to the definitions ─────────────────────────────


def test_the_update_records_the_starting_quantity_and_leaves_the_count(
    client, db_session, seed_accounts, cash_reading_agrees
):
    db = db_session
    ids = _three(client, db, seed_accounts)
    before = [_state(db, i) for i in ids]
    assert before == [
        (D("20"), D("0.55"), D("0")),
        (D("2"), D("2"), D("-8")),
        (D("6"), D("1.1"), D("0")),
    ]
    worth, ledger = _valuation(db), _ledger(db)
    assert worth == (21.6, 21.6)
    assert _rows(db)["inventory"]["status"] == "pass"

    realign.bring_to_definition(db)

    # the count and the average stay, and the movements now come to the count
    assert [_state(db, i) for i in ids] == [
        (count, average, count) for count, average, _moved in before
    ]
    assert _valuation(db) == worth and _ledger(db) == ledger
    made = _starting(db)
    assert [
        (
            m.item_id,
            m.movement_type,
            D(str(m.quantity)),
            D(str(m.unit_cost)),
            D(str(m.balance_qty)),
            D(str(m.balance_avg_cost)),
            m.source_id,
            m.transaction_id,
        )
        for m in made
    ] == [
        (
            ids[0],
            MovementType.ADJUSTMENT,
            D("20"),
            D("0.55"),
            D("20"),
            D("0.55"),
            ids[0],
            None,
        ),
        (
            ids[1],
            MovementType.ADJUSTMENT,
            D("10"),
            D("2"),
            D("2"),
            D("2"),
            ids[1],
            None,
        ),
        (
            ids[2],
            MovementType.ADJUSTMENT,
            D("6"),
            D("1.1"),
            D("6"),
            D("1.1"),
            ids[2],
            None,
        ),
    ]
    assert {m.memo for m in made} == {
        "A starting quantity from before 2.27.0 that was never recorded as a "
        f"stock movement, recorded by the update to {__version__}."
    }
    assert all(m.date is not None for m in made)

    found = _record(db)
    assert (found[realign.RECORDED], found["items"]) == (3, 0)
    said = (
        db.query(AuditLog)
        .filter(AuditLog.save_id == found["save_id"])
        .order_by(AuditLog.id)
        .all()
    )
    assert not [r for r in said if r.table_name == "items"], "no count moved"
    log = [r for r in said if r.table_name == "inventory_movements"]
    assert [(r.record_id, r.action, r.username, r.source) for r in log] == [
        (m.id, "INSERT", "system", f"update:{__version__}") for m in made
    ]
    assert log[0].new_values == {
        "item_id": ids[0],
        "movement_type": "adjustment",
        "quantity": "20.0000",
        "unit_cost": "0.5500",
        "balance_qty": "20.0000",
        "balance_avg_cost": "0.5500",
        "source_type": "starting_quantity",
        "source_id": ids[0],
        "memo": made[0].memo,
    }
    # the rows the list reads by their place are before these
    assert max(r.id for r in said if r.action == "UPDATE") < log[0].id

    rows = _rows(db)
    assert rows["inventory"]["status"] == "pass"
    assert rows["items_on_hand"]["status"] == "pass"
    row = rows["update_starting_quantities"]
    assert row["status"] == "pass"
    assert row["sentence"] == (
        "3 items had a starting quantity from before 2.27.0 that was never "
        f"recorded as a stock movement. The update to {__version__} on "
        f"{date.today().isoformat()} recorded each as one, with no change to the "
        "count, the average cost or the ledger."
    )
    assert [(d["type"], d["id"], d["number"], d["why"]) for d in row["documents"]] == [
        (
            "item",
            item_id,
            name,
            f"A starting quantity of {quantity} is recorded as a stock movement. "
            "Its count did not change.",
        )
        for item_id, name, quantity in zip(
            ids, ("Tissue", "Oil", "Powder"), (20, 10, 6)
        )
    ]
    sentences = " ".join(r["sentence"] for r in rows.values())
    assert "Adjust Quantity" not in sentences
    assert "count is now what its stock movements come to" not in sentences

    got = client.get("/api/reports/books-check/update").json()
    assert (got["starting_quantities"], got["counts_put_back"]) == (3, 0)
    assert got["items"] == 0 and len(got["about_items"]) == 1
    assert got["about_items"][0].startswith("3 items had a starting quantity")
    listed = client.get("/api/reports/books-check/update/changes").json()
    assert not [c for c in listed if c["type"] == "item"]
    # in the item's history, by its own word
    history = client.get(f"/api/items/{ids[0]}/movements").json()
    assert history[0]["source_type"] == "starting_quantity"

    # once: a second start writes nothing, and nothing is put back
    movements = db.query(InventoryMovement).count()
    assert realign.bring_to_definition(db) is None
    assert realign.put_back_lowered_counts(db) is None
    assert company_startup.run(lambda: db) == []
    assert db.query(InventoryMovement).count() == movements
    assert _record(db) == found


def test_one_starting_quantity_and_nothing_else_out_of_step_is_still_said(
    client, db_session, seed_accounts
):
    db = db_session
    item_id = _item(client, seed_accounts, "Tissue")
    with triggers_off(db):
        db.get(Item, item_id).quantity_on_hand = D("20")
    db.commit()
    db.query(Settings).filter(Settings.key == realign.SETTING).delete()
    db.commit()

    assert realign.bring_to_definition(db) == 0
    assert _state(db, item_id) == (D("20"), D("0"), D("20"))
    found = realign.record(db)
    assert found and found["seen"], "nothing changed: there is no notice to read"
    rows = _rows(db)
    assert "update_corrected" not in rows
    assert rows["update_starting_quantities"]["sentence"].startswith(
        "1 item had a starting quantity from before 2.27.0 that was never "
        f"recorded as a stock movement. The update to {__version__} on "
    )
    assert "recorded it as one" in rows["update_starting_quantities"]["sentence"]
    got = client.get("/api/reports/books-check/update").json()
    assert (got["changed"], got["notice"], got["starting_quantities"]) == (0, False, 1)


def test_a_count_lower_than_its_movements_and_an_untracked_one_are_as_before(
    client, db_session, seed_accounts
):
    db = db_session
    low = _item(client, seed_accounts, "Post cap")
    note = _item(client, seed_accounts, "Sample", tracked=False)
    r = client.post(f"/api/items/{low}/adjust", json={"quantity_delta": "9"})
    assert r.status_code == 200, r.text
    with triggers_off(db):
        db.get(Item, low).quantity_on_hand = D("4")
        db.get(Item, note).quantity_on_hand = D("7")
    db.commit()
    db.query(Settings).filter(Settings.key == realign.SETTING).delete()
    db.commit()

    realign.bring_to_definition(db)

    assert _state(db, low) == (D("9"), D("0"), D("9"))
    assert _state(db, note)[0] == D("7")
    assert _starting(db) == []
    found = _record(db)
    assert (found[realign.RECORDED], found["items"]) == (0, 1)
    row = (
        db.query(AuditLog).filter_by(save_id=found["save_id"], table_name="items").one()
    )
    assert (row.record_id, row.old_values, row.new_values) == (
        low,
        {"quantity_on_hand": "4.0000"},
        {"quantity_on_hand": "9.0000"},
    )
    rows = _rows(db)
    assert "update_starting_quantities" not in rows
    sentence = rows["update_corrected"]["sentence"]
    assert sentence.endswith("An item's count is now what its stock movements come to.")
    assert "Adjust Quantity" not in sentence
    doc = next(d for d in rows["update_corrected"]["documents"] if d["type"] == "item")
    assert doc["why"] == "Quantity on hand said 4, now says 9."


# ── books 2.34.0 brought to the definitions ──────────────────────────────


def test_counts_2_34_0_lowered_are_put_back_once(
    client, db_session, seed_accounts, monkeypatch, cash_reading_agrees
):
    db = db_session
    ids = _three(client, db, seed_accounts)
    tissue, oil, powder = ids
    # two more with a starting quantity and nothing else
    paste = _item(client, seed_accounts, "Paste")
    wax = _item(client, seed_accounts, "Wax")
    with triggers_off(db):
        db.get(Item, paste).quantity_on_hand = D("5")
        db.get(Item, wax).quantity_on_hand = D("3")
    db.commit()
    before = [_state(db, i) for i in ids]
    worth = _valuation(db)

    _as_2_34_0_did(db, monkeypatch)
    assert [_state(db, i)[0] for i in (*ids, paste, wax)] == [0, -8, 0, 0, 0]
    assert _valuation(db) == (-16.0, 21.6), "what the customer saw"
    lowered = _record(db)
    assert lowered["items"] == 5 and realign.RECORDED not in lowered

    # since then: Powder was entered again by hand, and Wax is no longer tracked
    r = client.post(
        f"/api/items/{powder}/adjust", json={"quantity_delta": "6", "unit_cost": "0"}
    )
    assert r.status_code == 200, r.text
    db.execute(
        sa.update(Item.__table__)
        .where(Item.__table__.c.id == wax)
        .values(track_inventory=False)
    )
    db.commit()
    ledger = _ledger(db)
    powder_now = _state(db, powder)

    assert company_startup.run(lambda: db) == []

    assert _state(db, tissue) == (D("20"), D("0.55"), D("20"))
    assert _state(db, oil) == (D("2"), D("2"), D("2"))
    assert [_state(db, i)[:2] for i in (tissue, oil)] == [b[:2] for b in before[:2]]
    assert _state(db, paste) == (D("5"), D("0"), D("5"))
    assert _state(db, powder) == powder_now, "adjusted by hand: left as it is"
    assert _state(db, wax)[0] == 0, "no longer tracked: left as it is"
    assert _ledger(db) == ledger
    # Tissue 11.00 and Oil 4.00 again; Powder, entered again at no cost, was left
    assert (worth[0], _valuation(db)[0]) == (21.6, 15.0)
    made = _starting(db)
    assert [(m.item_id, D(str(m.quantity)), D(str(m.balance_qty))) for m in made] == [
        (tissue, D("20"), D("20")),
        (oil, D("10"), D("2")),
        (paste, D("5"), D("5")),
    ]
    assert [(D(str(m.unit_cost)), m.transaction_id) for m in made] == [
        (D("0.55"), None),
        (D("2"), None),
        (D("0"), None),
    ]
    assert {m.memo for m in made} == {
        "A starting quantity from before 2.27.0 that was never recorded as a "
        f"stock movement. The update to {lowered['version']} lowered the count by "
        f"it; the update to {__version__} put the count back and recorded it."
    }

    found = _record(db)
    assert {k: found[k] for k in found if k.startswith("counts_")} == {
        "counts_put_back": 3,
        "counts_left_adjusted": 1,
        "counts_left_untracked": 1,
    }
    assert found["put_back_version"] == __version__
    assert found["save_id"] == lowered["save_id"], "the list is the one it was"
    log = (
        db.query(AuditLog)
        .filter(AuditLog.save_id == found["put_back_save_id"])
        .order_by(AuditLog.id)
        .all()
    )
    assert [(r.table_name, r.record_id, r.action, r.username) for r in log] == [
        ("inventory_movements", m.id, "INSERT", "system") for m in made
    ]
    assert {r.source for r in log} == {f"update:{__version__}"}
    assert log[0].id > found["put_back_after"]

    rows = _rows(db)
    assert rows["items_on_hand"]["status"] == "pass"
    assert "update_starting_quantities" not in rows
    sentence = rows["update_corrected"]["sentence"]
    assert "Adjust Quantity" not in sentence
    assert "count is now what its stock movements come to" not in sentence
    assert sentence.endswith(
        "Before 2.27.0 a starting quantity typed on a new item was not recorded "
        f"as a stock movement, and the update to {lowered['version']} lowered the "
        f"count of 5 items by it. The update to {__version__} put back the count "
        "of 3 items and recorded the starting quantity as a stock movement, with "
        "no change to the average cost or the ledger. 1 item adjusted by hand "
        "since was left as it is. 1 item no longer tracked, or deleted since, "
        "was left as it is."
    )
    # the 2.34.1 gate: a count left as it was read "now says 0" when the
    # hand adjustment had made it 6
    left = (
        "It was adjusted by hand since or is no longer tracked, so the update "
        f"to {__version__} left it as it is"
    )
    why = {
        d["number"]: d["why"]
        for d in rows["update_corrected"]["documents"]
        if d["type"] == "item"
    }
    assert why == {
        "Tissue": f"Quantity on hand said 20: the update to {lowered['version']} "
        f"lowered it to 0, and the update to {__version__} put it back.",
        "Oil": f"Quantity on hand said 2: the update to {lowered['version']} "
        f"lowered it to -8, and the update to {__version__} put it back.",
        "Paste": f"Quantity on hand said 5: the update to {lowered['version']} "
        f"lowered it to 0, and the update to {__version__} put it back.",
        "Powder": f"Quantity on hand said 6: the update to {lowered['version']} "
        f"lowered it to 0. {left}.",
        "Wax": f"Quantity on hand said 3: the update to {lowered['version']} "
        f"lowered it to 0. {left}.",
    }
    listed = {
        c["number"]: c["figures"][0]
        for c in client.get("/api/reports/books-check/update/changes").json()
        if c["type"] == "item"
    }
    assert (listed["Tissue"]["was"], listed["Tissue"]["now"]) == ("20", "20")
    assert listed["Tissue"]["note"] == (
        f"the update to {lowered['version']} lowered it to 0, and the update to "
        f"{__version__} put it back"
    )
    assert listed["Powder"] == {
        "field": "quantity_on_hand",
        "label": "Quantity on hand",
        "was": "6",
        "now": "6",
        "note": f"the update to {lowered['version']} lowered it to 0. {left}",
    }
    got = client.get("/api/reports/books-check/update").json()
    assert (got["counts_put_back"], got["starting_quantities"]) == (3, 0)
    assert len(got["about_items"]) == 4

    # once: a second start, and a second server, write nothing
    assert realign.put_back_lowered_counts(db) is None
    assert company_startup.run(lambda: db) == []
    assert len(_starting(db)) == 3 and _record(db) == found
    assert _state(db, tissue)[0] == D("20")


def test_books_2_34_0_found_right_are_marked_and_nothing_is_written(
    client, db_session, seed_accounts, monkeypatch
):
    db = db_session
    _item(client, seed_accounts, "Tissue")
    db.query(Settings).filter(Settings.key == realign.SETTING).delete()
    db.commit()
    assert realign.put_back_lowered_counts(db) is None, "not brought to them yet"
    assert _as_2_34_0_did(db, monkeypatch) == 0
    assert realign.put_back_lowered_counts(db) == 0
    assert _record(db)["counts_put_back"] == 0
    assert realign.put_back_lowered_counts(db) is None
    assert _starting(db) == [] and realign.record(db) is None


def test_books_just_restored_get_their_counts_back_without_a_restart(
    client, db_session, seed_accounts, monkeypatch
):
    db = db_session
    tissue = _three(client, db, seed_accounts)[0]
    _as_2_34_0_did(db, monkeypatch)
    assert _state(db, tissue)[0] == 0
    realign.after_restore(db)
    assert _state(db, tissue) == (D("20"), D("0.55"), D("20"))
    assert (company_startup.PUT_BACK, company_startup._put_back_lowered_counts) in (
        company_startup.PASSES
    )
    names = [name for name, _job in company_startup.PASSES]
    assert (
        names.index(company_startup.PUT_BACK)
        == names.index(company_startup.REALIGN) + 1
    )


@pytest.fixture(params=["sqlite", "postgresql"])
def either(request, tmp_path):
    if request.param == "sqlite":
        return "sqlite:///" + (tmp_path / "books.db").as_posix()
    return request.getfixturevalue("postgres_url")


def test_counts_are_put_back_on_sqlite_and_on_postgresql(either, monkeypatch):
    """The put-back's own statements (its claim on the record, the item it
    locks, the movement it writes) on both databases: the count 2.34.0
    lowered from 9 to 4 is 9 again, it is what the movements come to, and a
    second start and a second server write nothing."""
    from sqlalchemy.orm import sessionmaker

    from app.services import stored_figures

    engine, ids = _older_books(either)
    try:
        new_session = sessionmaker(bind=engine)
        with new_session() as db:
            _as_2_34_0_did(db, monkeypatch)
        with new_session() as db:
            assert db.get(Item, ids.item).quantity_on_hand == 4
            assert realign.put_back_lowered_counts(db) == 1
        with new_session() as db:
            assert db.get(Item, ids.item).quantity_on_hand == 9
            assert stored_figures.every(db) == {}
            last = db.scalars(
                sa.select(InventoryMovement)
                .where(InventoryMovement.item_id == ids.item)
                .order_by(InventoryMovement.id.desc())
            ).first()
            assert (last.quantity, last.balance_qty) == (5, 9)
            assert (last.source_type, last.transaction_id) == (
                realign.STARTING_QUANTITY,
                None,
            )
            found = _record(db)
            assert found[realign.PUT_BACK] == 1
        assert company_startup.run(new_session) == []
        with new_session() as db:
            assert realign.put_back_lowered_counts(db) is None
            assert realign.bring_to_definition(db) is None
            assert db.get(Item, ids.item).quantity_on_hand == 9
            assert _record(db) == found
    finally:
        engine.dispose()
