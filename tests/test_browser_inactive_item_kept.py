"""An invoice opened for editing keeps a line's item after the item is made
inactive, in a real browser against the real routes.

Found in the 2.33.1 gate's third round. The form offers active items only,
so the line's picker fell back to "--" and Save sent the line with no item.
The picker now lists the line's own item for that line, marked inactive;
the other lines are not offered it.
"""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)


def test_an_invoice_edited_keeps_its_lines_inactive_item(browser, company):
    client = company
    r = client.post(
        "/api/items", json={"name": "Test Item Retired", "item_type": "service"}
    )
    assert r.status_code == 201, r.text
    item_id = r.json()["id"]
    customer = client.get("/api/customers").json()[0]
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "date": "2026-04-01",
            "terms": "Net 30",
            "tax_rate": "0",
            "lines": [
                {
                    "item_id": item_id,
                    "description": "Test work",
                    "quantity": "1",
                    "rate": "100.00",
                    "line_order": 0,
                },
                {
                    "description": "No item",
                    "quantity": "1",
                    "rate": "20.00",
                    "line_order": 1,
                },
            ],
        },
    )
    assert r.status_code == 201, r.text
    invoice_id = r.json()["id"]
    r = client.put(f"/api/items/{item_id}", json={"is_active": False})
    assert r.status_code == 200, r.text

    page, handled = _open_at(browser, client, "#/invoices", height=900)
    try:
        page.evaluate(f"async () => {{ await InvoicesPage.showForm({invoice_id}); }}")
        page.wait_for_function(MODAL_SHOWN)
        page.locator("#inv-lines").wait_for(state="attached")
        settle(page, handled)
        picked = page.evaluate(
            """() => [...document.querySelectorAll('#inv-lines select.line-item')].map(s => ({
                value: s.value,
                text: s.selectedOptions[0] ? s.selectedOptions[0].textContent : '',
                offers: !![...s.options].find(o => o.textContent.includes('Test Item Retired')),
            }))"""
        )
        assert picked[0] == {
            "value": str(item_id),
            "text": "Test Item Retired (inactive)",
            "offers": True,
        }
        # the line with no item is not offered the inactive one
        assert picked[1]["value"] == "" and picked[1]["offers"] is False

        page.locator("#inv-lines .line-rate").first.fill("120")
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        page.wait_for_function(
            "() => document.getElementById('modal-overlay').classList.contains('hidden')"
        )
        settle(page, handled)
    finally:
        page.close()

    lines = client.get(f"/api/invoices/{invoice_id}").json()["lines"]
    assert lines[0]["item_id"] == item_id
    assert float(lines[0]["rate"]) == 120.0
    assert lines[1]["item_id"] is None
