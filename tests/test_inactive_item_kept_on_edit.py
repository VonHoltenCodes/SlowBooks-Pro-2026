"""A saved line keeps its item when the item has been made inactive since.

Found in the 2.33.1 gate's third round: the entry forms offer active items
only, so an invoice opened for editing showed "--" on such a line and saving
it sent no item. The shared picker now keeps the line's own item
(tests/js/item_picker_keeps_inactive.test.cjs). This is the server's half:
a save that names the inactive item the line already had is taken, and the
line still names it.
"""

from app.models.items import Item, ItemType


def _body(customer_id, item_id, rate):
    return {
        "customer_id": customer_id,
        "date": "2026-04-01",
        "terms": "Net 30",
        "tax_rate": "0",
        "lines": [
            {
                "item_id": item_id,
                "description": "Test work",
                "quantity": "1",
                "rate": rate,
                "line_order": 0,
            }
        ],
    }


def test_an_edit_keeps_the_lines_inactive_item(
    client, db_session, seed_accounts, seed_customer
):
    item = Item(
        name="Test Item A", item_type=ItemType.SERVICE, rate=100, is_active=True
    )
    db_session.add(item)
    db_session.commit()
    r = client.post("/api/invoices", json=_body(seed_customer.id, item.id, "100.00"))
    assert r.status_code == 201, r.text
    invoice_id = r.json()["id"]

    item.is_active = False
    db_session.commit()
    # the forms' list no longer offers it; the item itself can still be read
    assert item.id not in {
        i["id"] for i in client.get("/api/items?active_only=true").json()
    }
    held = client.get(f"/api/items/{item.id}")
    assert held.status_code == 200 and held.json()["name"] == "Test Item A"

    r = client.put(
        f"/api/invoices/{invoice_id}", json=_body(seed_customer.id, item.id, "120.00")
    )
    assert r.status_code == 200, r.text
    line = client.get(f"/api/invoices/{invoice_id}").json()["lines"][0]
    assert line["item_id"] == item.id
    assert float(line["rate"]) == 120.0
