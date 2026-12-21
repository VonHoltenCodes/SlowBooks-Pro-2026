"""An invoice's View names each line's item as the invoice holds it, an item
made inactive since included (2.33.1 gate round 2, NEW-318; #1231).

GET /invoices/{id} sends the item's name and code with each line, whatever
the item's state; the View reads them from there and no longer looks the
item up among the active items. The list (GET /invoices) leaves them empty,
so it does not read every line's item.
"""


def _invoice(client, customer_id, item_id):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer_id,
            "date": "2026-04-01",
            "terms": "Net 30",
            "tax_rate": "0",
            "lines": [
                {
                    "item_id": item_id,
                    "description": "Cabinet set",
                    "quantity": "1",
                    "rate": "100.00",
                    "line_order": 0,
                },
                {
                    "description": "Delivery",
                    "quantity": "1",
                    "rate": "20.00",
                    "line_order": 1,
                },
            ],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_view_names_an_item_made_inactive(
    client, db_session, seed_accounts, seed_customer
):
    from app.models.items import Item, ItemType

    item = Item(
        name="Oak Cabinet",
        code="OC-10",
        item_type=ItemType.SERVICE,
        rate=100,
        is_active=True,
    )
    db_session.add(item)
    db_session.commit()
    invoice_id = _invoice(client, seed_customer.id, item.id)

    lines = client.get(f"/api/invoices/{invoice_id}").json()["lines"]
    assert [(l["item_name"], l["item_code"]) for l in lines] == [
        ("Oak Cabinet", "OC-10"),
        (None, None),
    ]

    item.is_active = False
    db_session.commit()
    lines = client.get(f"/api/invoices/{invoice_id}").json()["lines"]
    assert lines[0]["item_id"] == item.id
    assert (lines[0]["item_name"], lines[0]["item_code"]) == ("Oak Cabinet", "OC-10")

    # the list does not read the items
    listed = client.get("/api/invoices").json()
    assert listed[0]["lines"][0]["item_name"] is None
