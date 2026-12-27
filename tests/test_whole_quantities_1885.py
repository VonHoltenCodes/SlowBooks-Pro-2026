"""Items that take whole quantities only (#1885).

Every quantity is a decimal, and a company that sells by the each never
wants 2.5 of one. The company's "Allow fractional quantities" setting
(``allow_fractional_quantities``, on by default) turned off, or an item's
own box (``allows_fractional_quantity``, on by default) unticked, holds the
item to whole quantities wherever a quantity of it is entered or changed:
'Line 2: Widget takes whole quantities, and 2.5 is not one.' Nothing
changes for a company that touches no setting, a quantity saved earlier is
left as it is, and nothing is rounded for anyone.
"""

from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.models.items import InventoryMovement, Item, MovementType
from app.services import inventory_service, whole_quantities

ROOT = Path(__file__).resolve().parents[1]
DAY = "2026-04-15"
WIDGET = "Widget takes whole quantities, and 2.5 is not one."


def _source(name):
    return (ROOT / "app" / "static" / name).read_text(encoding="utf-8")


def _ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json()


def _settings(client, **values):
    return client.put("/api/settings", json=values)


def _company(client, allow):
    _ok(_settings(client, allow_fractional_quantities="true" if allow else "false"))


def _item(client, name="Widget", **more):
    body = {"name": name, "item_type": "product", "rate": "25.00", "cost": "4.00"}
    return _ok(client.post("/api/items", json={**body, **more}), 201)


def _stock(client, seed_accounts, name="Widget", on_hand="10", **more):
    return _item(
        client,
        name,
        track_inventory=True,
        quantity_on_hand=on_hand,
        asset_account_id=seed_accounts["1300"].id,
        is_taxable=False,
        **more,
    )


def _whole_only(client, item, on=True):
    """Untick (or tick again) the item's own box."""
    return _ok(
        client.put(
            f"/api/items/{item['id']}", json={"allows_fractional_quantity": not on}
        )
    )


def _line(item, qty, rate="25", **more):
    return {
        "item_id": item["id"] if item else None,
        "description": "Sold",
        "quantity": str(qty),
        "rate": rate,
        **more,
    }


def _invoice(client, customer_id, *lines, **more):
    body = {"customer_id": customer_id, "date": DAY, "tax_rate": "0", **more}
    return client.post("/api/invoices", json={**body, "lines": list(lines)})


def _said(r, status=422):
    """The sentences a refusal answers with."""
    assert r.status_code == status, r.text
    detail = r.json()["detail"]
    if isinstance(detail, str):
        return [detail]
    return [entry["message"] for entry in detail]


def _on_hand(db_session, item):
    db_session.expire_all()
    return Decimal(str(db_session.get(Item, item["id"]).quantity_on_hand))


def _vendor(client, name="Harbor Supply"):
    return _ok(client.post("/api/vendors", json={"name": name}), 201)["id"]


# -------------------------------------------------------------------------
# Nothing changes for a company that touches no setting
# -------------------------------------------------------------------------


def test_a_company_that_touches_nothing_sells_fractions_as_always(
    client, db_session, seed_accounts, seed_customer
):
    settings = _ok(client.get("/api/settings"))
    assert settings["allow_fractional_quantities"] == "true"
    assert settings["new_items_allow_fractional_quantities"] == "true"
    widget = _stock(client, seed_accounts)
    assert widget["allows_fractional_quantity"] is True
    assert widget["whole_quantities_only"] is False
    r = _invoice(client, seed_customer.id, _line(widget, "2.5"))
    assert r.status_code == 201, r.text
    assert _on_hand(db_session, widget) == Decimal("7.5")


def test_an_item_made_without_the_column_allows_fractions(db_session):
    """Every item there is, and any row written without saying, allows
    fractions: the column's own default."""
    from app.models.items import ItemType

    item = Item(name="Hinge", item_type=ItemType.PRODUCT)
    db_session.add(item)
    db_session.commit()
    assert item.allows_fractional_quantity is True
    assert whole_quantities.takes_whole_only(db_session, item) is False


# -------------------------------------------------------------------------
# The settings and the item's box
# -------------------------------------------------------------------------


def test_the_settings_take_true_or_false_only(client):
    for key in ("allow_fractional_quantities", "new_items_allow_fractional_quantities"):
        assert _settings(client, **{key: "sometimes"}).status_code == 422
        _ok(_settings(client, **{key: "false"}))
        assert _ok(client.get("/api/settings"))[key] == "false"
        _ok(_settings(client, **{key: "true"}))
        assert _ok(client.get("/api/settings"))[key] == "true"


def test_a_new_item_starts_as_the_company_says(client):
    assert _item(client, "First")["allows_fractional_quantity"] is True
    _ok(_settings(client, new_items_allow_fractional_quantities="false"))
    second = _item(client, "Second")
    assert second["allows_fractional_quantity"] is False
    assert second["whole_quantities_only"] is True
    # said outright, the item's own answer wins either way
    third = _item(client, "Third", allows_fractional_quantity=True)
    assert third["allows_fractional_quantity"] is True
    assert third["whole_quantities_only"] is False
    _ok(_settings(client, new_items_allow_fractional_quantities="true"))
    fourth = _item(client, "Fourth", allows_fractional_quantity=False)
    assert fourth["whole_quantities_only"] is True
    # the earlier items are as they were made
    by_name = {i["name"]: i for i in _ok(client.get("/api/items"))}
    assert by_name["First"]["allows_fractional_quantity"] is True
    assert by_name["Second"]["allows_fractional_quantity"] is False


def test_the_items_box_is_read_and_changed_through_the_api(client):
    widget = _item(client)
    changed = _whole_only(client, widget)
    assert changed["allows_fractional_quantity"] is False
    assert changed["whole_quantities_only"] is True
    got = _ok(client.get(f"/api/items/{widget['id']}"))
    assert got["whole_quantities_only"] is True
    # an edit that does not mention the box leaves it
    _ok(client.put(f"/api/items/{widget['id']}", json={"rate": "30"}))
    assert _ok(client.get(f"/api/items/{widget['id']}"))["whole_quantities_only"]
    assert _whole_only(client, widget, on=False)["whole_quantities_only"] is False


def test_the_company_setting_off_covers_every_item_services_too(
    client, seed_accounts, seed_customer
):
    hours = _item(client, "Consulting hour", item_type="service")
    assert hours["whole_quantities_only"] is False
    _company(client, allow=False)
    got = _ok(client.get(f"/api/items/{hours['id']}"))
    # the item's own box is untouched; the company's setting is what holds it
    assert got["allows_fractional_quantity"] is True
    assert got["whole_quantities_only"] is True
    r = _invoice(client, seed_customer.id, _line(hours, "1.5", "120"))
    assert _said(r) == [
        "Line 1: Consulting hour takes whole quantities, and 1.5 is not one."
    ]
    assert _invoice(client, seed_customer.id, _line(hours, "2", "120")).status_code == (
        201
    )
    # turned back on, the item is as its own box says
    _company(client, allow=True)
    r = _invoice(client, seed_customer.id, _line(hours, "1.5", "120"))
    assert r.status_code == 201, r.text


def test_the_rule_is_one_function(db_session, client):
    widget = db_session.get(Item, _item(client)["id"])
    rule = whole_quantities.takes_whole_only
    assert rule(db_session, None) is False
    assert rule(db_session, widget) is False
    widget.allows_fractional_quantity = False
    db_session.commit()
    assert rule(db_session, widget) is True
    assert whole_quantities.whole_only_item_ids(db_session) == {widget.id}
    widget.allows_fractional_quantity = True
    db_session.commit()
    _company(client, allow=False)
    assert rule(db_session, widget) is True
    assert whole_quantities.whole_only_item_ids(db_session) == {widget.id}


@pytest.mark.parametrize(
    "quantity, whole",
    [
        ("2", True),
        ("2.0000", True),
        ("-3", True),
        ("0", True),
        ("2.5", False),
        ("0.0001", False),
        ("-1.25", False),
    ],
    ids=["two", "two-point-zero", "minus-three", "zero", "half", "tiny", "minus"],
)
def test_what_a_whole_quantity_is(quantity, whole):
    assert whole_quantities.is_whole(quantity) is whole
    assert whole_quantities.is_whole(Decimal(quantity)) is whole


def test_the_sentence():
    assert whole_quantities.line_sentence(2, "Widget", Decimal("2.5000")) == (
        "Line 2: " + WIDGET
    )
    assert whole_quantities.sentence("Bolt", "-0.25") == (
        "Bolt takes whole quantities, and -0.25 is not one."
    )


# -------------------------------------------------------------------------
# Sales
# -------------------------------------------------------------------------


def test_an_invoice_line_of_a_whole_only_item_is_whole(
    client, db_session, seed_accounts, seed_customer
):
    widget = _stock(client, seed_accounts)
    bolt = _stock(client, seed_accounts, "Bolt")
    _whole_only(client, widget)
    r = _invoice(client, seed_customer.id, _line(bolt, "1.5"), _line(widget, "2.5"))
    assert _said(r) == ["Line 2: " + WIDGET]
    # the error is the line's own, where the page looks for it
    assert r.json()["detail"][0]["loc"] == ["body", "lines", 1]
    assert r.json()["detail"][0]["type"] == "value_error"
    # nothing was written
    assert _on_hand(db_session, widget) == Decimal("10")
    assert _on_hand(db_session, bolt) == Decimal("10")
    # every such line is named
    r = _invoice(client, seed_customer.id, _line(widget, "2.5"), _line(widget, "0.5"))
    assert _said(r) == [
        "Line 1: " + WIDGET,
        "Line 2: Widget takes whole quantities, and 0.5 is not one.",
    ]
    r = _invoice(client, seed_customer.id, _line(bolt, "1.5"), _line(widget, "3.0"))
    assert r.status_code == 201, r.text
    assert _on_hand(db_session, widget) == Decimal("7")
    # a line with no item is nobody's quantity
    assert _invoice(client, seed_customer.id, _line(None, "2.5")).status_code == 201


def test_a_draft_invoice_is_held_to_it_too(client, seed_accounts, seed_customer):
    widget = _item(client, allows_fractional_quantity=False)
    r = _invoice(client, seed_customer.id, _line(widget, "2.5"), status="draft")
    assert _said(r) == ["Line 1: " + WIDGET]


def test_a_sales_receipt_an_estimate_a_recurring_invoice_and_a_credit_memo(
    client, seed_accounts, seed_customer
):
    widget = _item(client, allows_fractional_quantity=False)
    head = {"customer_id": seed_customer.id, "date": DAY, "tax_rate": "0"}
    bad, good = [_line(widget, "2.5")], [_line(widget, "2")]
    for path, more in (
        ("/api/sales-receipts", {"method": "Cash"}),
        ("/api/estimates", {}),
        ("/api/credit-memos", {}),
    ):
        r = client.post(path, json={**head, **more, "lines": bad})
        assert _said(r) == ["Line 1: " + WIDGET], path
        r = client.post(path, json={**head, **more, "lines": good})
        assert r.status_code == 201, (path, r.text)
    schedule = {
        "customer_id": seed_customer.id,
        "frequency": "monthly",
        "start_date": DAY,
        "tax_rate": 0,
    }
    r = client.post("/api/recurring", json={**schedule, "lines": bad})
    assert _said(r) == ["Line 1: " + WIDGET]
    assert client.post(
        "/api/recurring", json={**schedule, "lines": good}
    ).status_code == (201)


# -------------------------------------------------------------------------
# Existing data is left alone
# -------------------------------------------------------------------------


def test_an_invoice_saved_earlier_still_opens_edits_and_voids(
    client, db_session, seed_accounts, seed_customer
):
    widget = _stock(client, seed_accounts)
    bolt = _stock(client, seed_accounts, "Bolt")
    inv = _ok(_invoice(client, seed_customer.id, _line(widget, "2.5")), 201)
    assert _on_hand(db_session, widget) == Decimal("7.5")
    _whole_only(client, widget)
    # it opens, as it was saved
    got = _ok(client.get(f"/api/invoices/{inv['id']}"))
    assert Decimal(str(got["lines"][0]["quantity"])) == Decimal("2.5")
    path = f"/api/invoices/{inv['id']}"
    # the line sent back as it was stands, beside a new whole line
    r = client.put(path, json={"lines": [_line(widget, "2.5"), _line(bolt, "1")]})
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("7.5")
    # a changed quantity must be whole
    r = client.put(path, json={"lines": [_line(widget, "3.5"), _line(bolt, "1")]})
    assert _said(r) == ["Line 1: Widget takes whole quantities, and 3.5 is not one."]
    # and a second line of the same 2.5 is a new one
    r = client.put(path, json={"lines": [_line(widget, "2.5"), _line(widget, "2.5")]})
    assert _said(r) == ["Line 2: " + WIDGET]
    # changed to a whole number, it saves, and the stock moves by the change
    r = client.put(path, json={"lines": [_line(widget, "3"), _line(bolt, "1")]})
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("7")
    # and now 2.5 is no longer the saved quantity
    r = client.put(path, json={"lines": [_line(widget, "2.5")]})
    assert _said(r) == ["Line 1: " + WIDGET]


def test_a_fractional_invoice_voids_after_the_item_turns_whole(
    client, db_session, seed_accounts, seed_customer
):
    widget = _stock(client, seed_accounts)
    inv = _ok(_invoice(client, seed_customer.id, _line(widget, "2.5")), 201)
    _company(client, allow=False)
    r = client.post(f"/api/invoices/{inv['id']}/void")
    assert r.status_code == 200, r.text
    # exactly what went out came back; nothing was rounded
    assert _on_hand(db_session, widget) == Decimal("10")


def test_a_line_removed_from_an_older_invoice_goes_back_as_it_went(
    client, db_session, seed_accounts, seed_customer
):
    widget = _stock(client, seed_accounts)
    inv = _ok(
        _invoice(client, seed_customer.id, _line(widget, "2.5"), _line(None, "1")), 201
    )
    _whole_only(client, widget)
    r = client.put(f"/api/invoices/{inv['id']}", json={"lines": [_line(None, "1")]})
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("10")


def test_documents_made_from_a_saved_one_carry_its_quantities(
    client, db_session, seed_accounts, seed_customer
):
    """An estimate turned into an invoice, an invoice duplicated and a
    recurring invoice's run copy quantities that were saved when they were
    allowed; nobody is entering them."""
    widget = _stock(client, seed_accounts, on_hand="20")
    head = {"customer_id": seed_customer.id, "date": DAY, "tax_rate": "0"}
    lines = [_line(widget, "2.5")]
    estimate = _ok(client.post("/api/estimates", json={**head, "lines": lines}), 201)
    invoice = _ok(_invoice(client, seed_customer.id, *lines), 201)
    schedule = _ok(
        client.post(
            "/api/recurring",
            json={
                "customer_id": seed_customer.id,
                "frequency": "monthly",
                "start_date": DAY,
                "tax_rate": 0,
                "lines": lines,
            },
        ),
        201,
    )
    assert _on_hand(db_session, widget) == Decimal("17.5")
    _whole_only(client, widget)

    r = client.post(f"/api/estimates/{estimate['id']}/convert")
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("15")
    r = client.post(f"/api/invoices/{invoice['id']}/duplicate")
    assert r.status_code == 201, r.text
    assert _on_hand(db_session, widget) == Decimal("12.5")
    r = client.post(f"/api/recurring/{schedule['id']}/generate")
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("10")
    # the saved estimate and schedule themselves: an unchanged line stands,
    # a changed one must be whole
    for path in (
        f"/api/estimates/{estimate['id']}",
        f"/api/recurring/{schedule['id']}",
    ):
        assert client.put(path, json={"lines": lines}).status_code == 200, path
        r = client.put(path, json={"lines": [_line(widget, "1.5")]})
        assert _said(r) == [
            "Line 1: Widget takes whole quantities, and 1.5 is not one."
        ], path


def test_a_credit_memo_replaced_keeps_its_saved_line(
    client, seed_accounts, seed_customer
):
    widget = _item(client)
    head = {"customer_id": seed_customer.id, "date": DAY, "tax_rate": "0"}
    memo = _ok(
        client.post(
            "/api/credit-memos", json={**head, "lines": [_line(widget, "2.5")]}
        ),
        201,
    )
    _whole_only(client, widget)
    path = f"/api/credit-memos/{memo['id']}/replace"
    r = client.post(path, json={**head, "lines": [_line(widget, "1.5")]})
    assert _said(r) == ["Line 1: Widget takes whole quantities, and 1.5 is not one."]
    # refused whole: the original is still the open credit memo
    assert _ok(client.get(f"/api/credit-memos/{memo['id']}"))["status"] != "void"
    r = client.post(
        path, json={**head, "notes": "Reworded", "lines": [_line(widget, "2.5")]}
    )
    assert r.status_code == 200, r.text


# -------------------------------------------------------------------------
# Purchasing
# -------------------------------------------------------------------------


def _purchase_line(item, qty, accounts, rate="4"):
    return {
        "item_id": item["id"],
        "account_id": accounts["1300"].id,
        "description": "Received",
        "quantity": str(qty),
        "rate": rate,
    }


def test_a_bill_line_of_a_whole_only_item_is_whole(client, db_session, seed_accounts):
    widget = _stock(client, seed_accounts)
    vendor = _vendor(client)
    head = {"vendor_id": vendor, "date": DAY}

    def bill(number, qty):
        return client.post(
            "/api/bills",
            json={
                **head,
                "bill_number": number,
                "lines": [_purchase_line(widget, qty, seed_accounts)],
            },
        )

    older = _ok(bill("B-1", "2.5"), 201)
    assert _on_hand(db_session, widget) == Decimal("12.5")
    _whole_only(client, widget)
    assert _said(bill("B-2", "2.5")) == ["Line 1: " + WIDGET]
    assert bill("B-2", "3").status_code == 201
    assert _on_hand(db_session, widget) == Decimal("15.5")

    path = f"/api/bills/{older['id']}"
    line = _purchase_line(widget, "2.5", seed_accounts)
    # the older bill: a header edit and its own line sent back both save,
    # and its receipt is taken out and put back as it was
    r = client.put(path, json={"notes": "Checked against the packing slip"})
    assert r.status_code == 200, r.text
    r = client.put(path, json={"lines": [line], "date": "2026-04-16"})
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("15.5")
    r = client.put(path, json={"lines": [{**line, "quantity": "1.5"}]})
    assert _said(r) == ["Line 1: Widget takes whole quantities, and 1.5 is not one."]
    r = client.post(f"{path}/void")
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("13")


def test_a_purchase_order_and_the_bill_made_from_it(client, db_session, seed_accounts):
    widget = _stock(client, seed_accounts)
    vendor = _vendor(client)
    head = {"vendor_id": vendor, "date": DAY}
    line = {
        "item_id": widget["id"],
        "description": "Widgets",
        "quantity": "2.5",
        "rate": "4",
    }
    older = _ok(
        client.post("/api/purchase-orders", json={**head, "lines": [line]}), 201
    )
    _whole_only(client, widget)
    r = client.post("/api/purchase-orders", json={**head, "lines": [line]})
    assert _said(r) == ["Line 1: " + WIDGET]
    r = client.post(
        "/api/purchase-orders", json={**head, "lines": [{**line, "quantity": "3"}]}
    )
    assert r.status_code == 201, r.text
    # the older order: its saved line stands, a changed one must be whole
    path = f"/api/purchase-orders/{older['id']}"
    kept = {**line, "id": _ok(client.get(path))["lines"][0]["id"]}
    assert client.put(path, json={"lines": [kept]}).status_code == 200
    r = client.put(path, json={"lines": [{**kept, "quantity": "1.5"}]})
    assert _said(r) == ["Line 1: Widget takes whole quantities, and 1.5 is not one."]
    # received as ordered: the bill carries the order's own quantity
    r = client.post(
        f"{path}/convert-to-bill",
        json={
            "lines": [{"line_id": kept["id"], "account_id": seed_accounts["1300"].id}]
        },
    )
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("12.5")


def test_a_vendor_credit_line_of_a_whole_only_item_is_whole(client, seed_accounts):
    widget = _stock(client, seed_accounts)
    _whole_only(client, widget)
    head = {"vendor_id": _vendor(client), "date": DAY}
    r = client.post(
        "/api/vendor-credits",
        json={**head, "lines": [_purchase_line(widget, "2.5", seed_accounts)]},
    )
    assert _said(r) == ["Line 1: " + WIDGET]
    r = client.post(
        "/api/vendor-credits",
        json={**head, "lines": [_purchase_line(widget, "2", seed_accounts)]},
    )
    assert r.status_code == 201, r.text


def test_a_memorized_bill_and_the_bills_it_enters(client, db_session, seed_accounts):
    widget = _stock(client, seed_accounts)
    body = {
        "kind": "bill",
        "name": "Weekly widgets",
        "mode": "remind",
        "frequency": "monthly",
        "start_date": "2026-01-31",
        "vendor_id": _vendor(client),
        "lines": [_purchase_line(widget, "2.5", seed_accounts)],
    }
    older = _ok(client.post("/api/memorized", json=body), 201)
    _whole_only(client, widget)
    r = client.post("/api/memorized", json={**body, "name": "Another"})
    assert _said(r) == ["Line 1: " + WIDGET]
    path = f"/api/memorized/{older['id']}"
    # the saved template: renamed with its line as it was, it saves; a
    # changed quantity must be whole
    assert client.put(path, json={"name": "Widgets, weekly"}).status_code == 200
    assert client.put(path, json={"lines": body["lines"]}).status_code == 200
    r = client.put(path, json={"lines": [_purchase_line(widget, "1.5", seed_accounts)]})
    assert _said(r) == ["Line 1: Widget takes whole quantities, and 1.5 is not one."]
    # entering it carries the template's own quantity
    r = client.post(f"{path}/enter")
    assert r.status_code == 200, r.text
    assert _on_hand(db_session, widget) == Decimal("12.5")


# -------------------------------------------------------------------------
# Counts: the opening quantity and adjustments
# -------------------------------------------------------------------------


def test_a_starting_quantity_is_a_quantity_entered(client, seed_accounts):
    for tracked in (True, False):
        r = client.post(
            "/api/items",
            json={
                "name": f"Widget {tracked}",
                "item_type": "product",
                "cost": "4.00",
                "track_inventory": tracked,
                "quantity_on_hand": "2.5",
                "asset_account_id": seed_accounts["1300"].id,
                "allows_fractional_quantity": False,
            },
        )
        assert _said(r) == [
            f"Widget {tracked} takes whole quantities, and 2.5 is not one."
        ]
    assert client.get("/api/items").json() == []
    _company(client, allow=False)
    r = client.post(
        "/api/items",
        json={"name": "Bolt", "item_type": "product", "quantity_on_hand": "0.5"},
    )
    assert _said(r) == ["Bolt takes whole quantities, and 0.5 is not one."]


def test_a_count_with_a_fraction_can_be_made_whole_by_an_adjustment(
    client, db_session, seed_accounts
):
    """An item whose count is not whole can still have its box turned off,
    and an adjustment is how the count is put right."""
    widget = _stock(client, seed_accounts, on_hand="2.5")
    changed = _whole_only(client, widget)
    assert changed["whole_quantities_only"] is True
    assert Decimal(str(changed["quantity_on_hand"])) == Decimal("2.5")
    adjust = f"/api/items/{widget['id']}/adjust"
    # a change that is neither whole nor brings the count to a whole number
    r = client.post(adjust, json={"quantity_delta": "0.3"})
    assert _said(r) == ["Widget takes whole quantities, and 0.3 is not one."]
    assert _on_hand(db_session, widget) == Decimal("2.5")
    # a whole change is a whole quantity, whatever the count
    assert client.post(adjust, json={"quantity_delta": "1"}).status_code == 200
    assert _on_hand(db_session, widget) == Decimal("3.5")
    # and the half that makes it whole is how it is put right
    assert client.post(adjust, json={"quantity_delta": "-0.5"}).status_code == 200
    assert _on_hand(db_session, widget) == Decimal("3")
    r = client.post(adjust, json={"quantity_delta": "0.5"})
    assert _said(r) == ["Widget takes whole quantities, and 0.5 is not one."]


def test_an_adjustment_of_several_items(client, db_session, seed_accounts):
    widget = _stock(client, seed_accounts, on_hand="2.5")
    bolt = _stock(client, seed_accounts, "Bolt", on_hand="10")
    gear = _stock(client, seed_accounts, "Gear", on_hand="4")
    _whole_only(client, widget)
    _whole_only(client, gear)

    def adjust(*lines):
        return client.post("/api/inventory/adjustments", json={"lines": list(lines)})

    r = adjust(
        {"item_id": bolt["id"], "quantity_delta": "0.5"},
        {"item_id": widget["id"], "new_quantity": "4.5"},
        {"item_id": gear["id"], "quantity_delta": "-1.25"},
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "Nothing was posted. Line 2: Widget takes whole quantities, and 4.5 is "
        "not one. Line 3: Gear takes whole quantities, and -1.25 is not one."
    )
    assert _on_hand(db_session, bolt) == Decimal("10")
    # a count set to a whole number is whole, though the change is not
    r = adjust(
        {"item_id": bolt["id"], "quantity_delta": "0.5"},
        {"item_id": widget["id"], "new_quantity": "4"},
        {"item_id": gear["id"], "quantity_delta": "-1"},
    )
    assert r.status_code == 201, r.text
    assert _on_hand(db_session, widget) == Decimal("4")
    assert _on_hand(db_session, bolt) == Decimal("10.5")
    assert _on_hand(db_session, gear) == Decimal("3")


# -------------------------------------------------------------------------
# The backstop on the one function every movement is written by
# -------------------------------------------------------------------------


def test_a_fractional_movement_no_check_let_through_is_refused(
    client, db_session, seed_accounts
):
    widget = _stock(client, seed_accounts)
    bolt = _stock(client, seed_accounts, "Bolt")
    _whole_only(client, widget)
    item = db_session.get(Item, widget["id"])
    other = db_session.get(Item, bolt["id"])

    def move(of, kind, quantity):
        return inventory_service._append_movement(
            db_session, of, kind, Decimal(quantity), Decimal("4")
        )

    for kind, quantity in (
        (MovementType.SALE, "-2.5"),
        (MovementType.PURCHASE, "0.25"),
        (MovementType.ADJUSTMENT, "-1.5"),
        (MovementType.RETURN_IN, "0.5"),
    ):
        with pytest.raises(HTTPException) as refused:
            move(item, kind, quantity)
        assert refused.value.status_code == 422
        assert "Widget takes whole quantities" in refused.value.detail
    # a whole movement, and any movement of an item that allows fractions
    assert move(item, MovementType.SALE, "-2")
    assert move(other, MovementType.SALE, "-2.5")
    db_session.commit()
    assert db_session.query(InventoryMovement).filter_by(item_id=item.id).count() == 2


def test_the_backstop_lets_a_reversal_of_an_older_movement_through(
    client, db_session, seed_accounts
):
    widget = _stock(client, seed_accounts)
    item = db_session.get(Item, widget["id"])
    sale = inventory_service.record_sale(
        db_session, item, Decimal("2.5"), "invoice", 9003
    )
    db_session.commit()
    _company(client, allow=False)
    db_session.expire_all()
    item = db_session.get(Item, widget["id"])
    # the system's own void of what went out earlier
    back = inventory_service.reverse_sale(
        db_session,
        item,
        Decimal("2.5"),
        "invoice_void",
        9003,
        original_source_type="invoice",
        original_source_id=9003,
    )
    db_session.commit()
    assert back.movement_type == MovementType.VOID
    assert back.reverses_movement_id == sale.id
    assert _on_hand(db_session, widget) == Decimal("10")


def test_a_request_whose_quantities_were_checked_moves_them(
    client, db_session, seed_accounts
):
    """What the document's own check let stand (a saved line, sent back),
    the backstop does not refuse a second time."""
    widget = _stock(client, seed_accounts)
    item = db_session.get(Item, widget["id"])
    item.allows_fractional_quantity = False
    db_session.commit()
    saved = [{"item_id": item.id, "quantity": Decimal("2.5")}]
    whole_quantities.refuse_fractional_lines(db_session, saved, before=saved)
    assert inventory_service.record_sale(
        db_session, item, Decimal("2.5"), "invoice", 9004
    )
    db_session.rollback()


def test_saved_lines_stand_only_while_the_document_is_being_made(client, db_session):
    widget = _item(client, allows_fractional_quantity=False)
    lines = [{"item_id": widget["id"], "quantity": "2.5"}]
    assert whole_quantities.fractional_line_sentence(db_session, lines) == (
        "Line 1: " + WIDGET
    )
    with whole_quantities.standing(db_session, lines):
        assert whole_quantities.fractional_line_sentence(db_session, lines) is None
        # once for each saved line
        assert whole_quantities.fractional_line_sentence(db_session, lines + lines) == (
            "Line 2: " + WIDGET
        )
    assert whole_quantities.fractional_line_sentence(db_session, lines) == (
        "Line 1: " + WIDGET
    )


# -------------------------------------------------------------------------
# Imports
# -------------------------------------------------------------------------


def test_an_invoice_file_row_with_a_fraction_of_a_whole_only_item_is_refused(
    client, db_session, seed_accounts, seed_customer
):
    from app.services.csv_invoice_import import import_invoices

    _item(client, allows_fractional_quantity=False)
    _item(client, "Bolt")
    text = (
        "invoice_number,customer,date,item,quantity,rate\n"
        f"9001,{seed_customer.name},2026-04-15,Widget,2.5,25\n"
        f"9002,{seed_customer.name},2026-04-15,Bolt,2.5,25\n"
        f"9003,{seed_customer.name},2026-04-15,Widget,3,25\n"
    )
    report = import_invoices(db_session, text, dry_run=True)
    assert [p for p in report["errors"] if "whole quantities" in p] == [
        "Row 2: " + WIDGET
    ]


def test_an_imported_item_starts_as_the_company_says(client, db_session):
    from app.services.csv_import import import_items

    _ok(_settings(client, new_items_allow_fractional_quantities="false"))
    import_items(db_session, "Name,Type,Rate,Cost\nGate latch,product,12,5\n")
    db_session.commit()
    latch = db_session.query(Item).filter_by(name="Gate latch").one()
    assert latch.allows_fractional_quantity is False


# -------------------------------------------------------------------------
# The screens (read as source; the browser cases are in
# tests/test_browser_new_lines_taxable.py)
# -------------------------------------------------------------------------


def test_the_settings_page_asks_both_and_says_what_off_covers():
    js = _source("js/settings.js")
    assert 'name="allow_fractional_quantities" value="true" data-bool' in js
    assert 'name="new_items_allow_fractional_quantities" value="true" data-bool' in js
    assert "services and hours billed" in js


def test_the_item_form_has_the_box_for_every_item_type():
    js = _source("js/items.js")
    assert 'name="allows_fractional_quantity"' in js
    assert (
        "if (form.allows_fractional_quantity) data.allows_fractional_quantity = "
        "form.allows_fractional_quantity.checked;" in js
    )
    # shown only while the company allows fractions, and offered whatever
    # the item's type: it sits outside the product-only groups
    assert "${ItemsPage.companyAllowsFractions() ? `<div" in js
    assert "An inventory adjustment can make it one." in js


def test_the_sentence_keeps_the_items_name_as_the_company_wrote_it():
    """The item's name is data: the vocabulary swap rewords the prose around
    it and never the name, also when sentences are joined."""
    from app.services import whole_quantities as wq

    one = wq.sentence("Customer Deposit Slip", "2.5")
    assert one == "Customer Deposit Slip takes whole quantities, and 2.5 is not one."
    assert ("Customer Deposit Slip", True) in one.parts
    lined = wq.line_sentence(2, "Customer Deposit Slip", "2.5")
    assert lined.startswith("Line 2: ")
    assert ("Customer Deposit Slip", True) in lined.parts
