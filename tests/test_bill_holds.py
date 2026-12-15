"""AP bill payment holds (on_hold + hold_reason).

A bill placed on payment hold is visibly flagged on the Bills and Pay Bills
screens and refused with 409 Conflict by POST /api/bill-payments until the
hold is explicitly released. Placing or releasing a hold does not post to the
ledger, so it is allowed even on a bill dated inside a closed period.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/static/js"


def _vendor(client, name="Cedar Creek Supply"):
    r = client.post("/api/vendors", json={"name": name})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _bill(client, seed_accounts, vendor_id, **extra):
    body = {
        "vendor_id": vendor_id,
        "date": "2026-10-01",
        "terms": "Net 30",
        "lines": [
            {
                "account_id": seed_accounts["6900"].id,
                "description": "Jobsite materials",
                "amount": 250,
                "line_order": 0,
            }
        ],
    }
    body.update(extra)
    return client.post("/api/bills", json=body)


def _pay_bill(client, seed_accounts, vendor_id, bill_id, amount=250):
    return client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor_id,
            "date": "2026-10-15",
            "amount": amount,
            "method": "check",
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [{"bill_id": bill_id, "amount": amount}],
        },
    )


def test_create_bill_on_hold_and_block_payment_until_released(client, seed_accounts):
    v = _vendor(client)
    r = _bill(
        client,
        seed_accounts,
        v["id"],
        on_hold=True,
        hold_reason="Awaiting revised invoice",
    )
    assert r.status_code == 201, r.text
    bill = r.json()
    assert bill["on_hold"] is True
    assert bill["hold_reason"] == "Awaiting revised invoice"

    # Attempting to pay a held bill is refused with 409 and explains the reason.
    pay = _pay_bill(client, seed_accounts, v["id"], bill["id"])
    assert pay.status_code == 409, pay.text
    assert "payment hold" in pay.json()["detail"].lower()
    assert "Awaiting revised invoice" in pay.json()["detail"]

    # Releasing the hold clears both fields and allows payment.
    rel = client.post(f"/api/bills/{bill['id']}/release-hold")
    assert rel.status_code == 200, rel.text
    assert rel.json()["on_hold"] is False
    assert rel.json()["hold_reason"] is None

    pay_ok = _pay_bill(client, seed_accounts, v["id"], bill["id"])
    assert pay_ok.status_code == 201, pay_ok.text


def test_place_hold_endpoint_and_paid_or_void_guards(client, seed_accounts):
    v = _vendor(client, "Maple Ridge Rentals")
    bill = _bill(client, seed_accounts, v["id"]).json()
    assert bill["on_hold"] is False

    # Place hold via dedicated endpoint.
    held = client.post(
        f"/api/bills/{bill['id']}/hold",
        json={"reason": "  Damaged delivery  "},
    )
    assert held.status_code == 200, held.text
    assert held.json()["on_hold"] is True
    assert held.json()["hold_reason"] == "Damaged delivery"

    # Voiding a bill prevents placing a hold afterward.
    v_resp = client.post(f"/api/bills/{bill['id']}/void")
    assert v_resp.status_code == 200, v_resp.text
    bad_void = client.post(f"/api/bills/{bill['id']}/hold", json={"reason": "Late"})
    assert bad_void.status_code == 400, bad_void.text

    # Paying a second bill prevents placing a hold afterward.
    bill2 = _bill(client, seed_accounts, v["id"], bill_number="MR-2").json()
    paid = _pay_bill(client, seed_accounts, v["id"], bill2["id"])
    assert paid.status_code == 201, paid.text
    bad_paid = client.post(f"/api/bills/{bill2['id']}/hold", json={"reason": "Late"})
    assert bad_paid.status_code == 400, bad_paid.text


def test_put_bill_hold_toggle_allowed_in_closed_period(client, seed_accounts):
    v = _vendor(client, "Pinehurst Electric")
    bill = _bill(client, seed_accounts, v["id"], date="2026-08-15").json()

    # Close the books after the bill's date.
    s = client.put("/api/settings", json={"closing_date": "2026-09-30"})
    assert s.status_code == 200, s.text

    # Hold metadata does not move money, so PUT works across the closing date.
    u = client.put(
        f"/api/bills/{bill['id']}",
        json={"on_hold": True, "hold_reason": "Pending lien waiver"},
    )
    assert u.status_code == 200, u.text
    assert u.json()["on_hold"] is True
    assert u.json()["hold_reason"] == "Pending lien waiver"

    # Clearing on_hold via PUT also clears hold_reason automatically.
    u2 = client.put(f"/api/bills/{bill['id']}", json={"on_hold": False})
    assert u2.status_code == 200, u2.text
    assert u2.json()["on_hold"] is False
    assert u2.json()["hold_reason"] is None


def test_pay_bills_ui_disables_held_rows_and_registers_write_handler():
    bills_js = (JS / "bills.js").read_text()
    app_js = (JS / "app.js").read_text()
    assert "BillsPage.toggleHold" in app_js
    assert "ON HOLD" in bills_js
    assert "/release-hold" in bills_js
    assert "AccountQuickAdd.register('bill'" in bills_js
