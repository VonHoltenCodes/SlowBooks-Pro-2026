"""An inactive item with stock on hand stays in the inventory valuation
(#1804).

Making an item inactive posts nothing and leaves its quantity and average
cost alone, so the ledger's Inventory still holds what it is worth. The
valuation counted active items only: the stock's value dropped out of the
total, and the valuation no longer matched the ledger. Hiding an item from
new documents does not change what the inventory is worth."""

from decimal import Decimal

from app.models.items import Item
from app.services.books_check import books_check
from tests.test_books_check_893 import agreeing  # noqa: F401  (the fixture)
from tests.test_inventory import (
    _create_bill_for_inventory,
    _mk_tracked_item,
    _seed_vendor,
)


def _valuation(client):
    r = client.get("/api/items/valuation")
    assert r.status_code == 200, r.text
    return r.json()


def _stocked(client, db_session, seed_accounts, qty=10, cost="100.00"):
    vendor = _seed_vendor(db_session)
    item = _mk_tracked_item(db_session, seed_accounts)
    _create_bill_for_inventory(client, vendor.id, item.id, qty=qty, unit_cost=cost)
    return item.id


def _deactivate(client, item_id):
    r = client.delete(f"/api/items/{item_id}")
    assert r.status_code == 200, r.text


def test_an_item_made_inactive_keeps_its_value_in_the_total(
    client, db_session, seed_accounts
):
    item = _stocked(client, db_session, seed_accounts)
    before = _valuation(client)
    assert before["total_value"] == 1000.0 and before["ledger_balance"] == 1000.0
    assert before["item_count"] == 1 and before["ledger_note"] is None

    _deactivate(client, item)
    db_session.expire_all()
    assert db_session.get(Item, item).quantity_on_hand == Decimal("10")
    after = _valuation(client)
    assert after["total_value"] == 1000.0 and after["ledger_balance"] == 1000.0
    assert after["item_count"] == 1
    assert after["ledger_note"] is None  # nothing to explain: they agree


def test_an_inactive_item_with_nothing_on_hand_is_not_counted(
    client, db_session, seed_accounts
):
    item = _mk_tracked_item(db_session, seed_accounts, name="Retired")
    assert _valuation(client)["item_count"] == 1
    _deactivate(client, item.id)
    after = _valuation(client)
    assert after["item_count"] == 0 and after["total_value"] == 0


def test_an_inactive_item_is_not_low_on_stock(client, db_session, seed_accounts):
    # 3 on hand against a reorder point of 5
    item = _stocked(client, db_session, seed_accounts, qty=3)
    assert _valuation(client)["low_stock_count"] == 1
    _deactivate(client, item)
    after = _valuation(client)
    assert after["low_stock_count"] == 0
    assert after["total_value"] == 300.0 and after["item_count"] == 1
    assert client.get("/api/items/low-stock").json() == []


def test_books_check_still_ties_inventory_to_the_ledger(
    agreeing, db_session  # noqa: F811
):
    loaf = db_session.get(Item, agreeing["loaf"])
    assert Decimal(str(loaf.quantity_on_hand)) * Decimal(str(loaf.avg_cost)) != 0
    loaf.is_active = False
    db_session.commit()
    db_session.expire_all()
    rows = {r["key"]: r for r in books_check(db_session)["rows"]}
    inventory = rows["inventory"]
    assert inventory["status"] == "pass", inventory
    assert inventory["subledger"] == inventory["control"]
