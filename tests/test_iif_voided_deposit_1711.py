"""The IIF deposits export leaves voided deposits out (#1711).

A voided deposit posts a reversing ``deposit_void`` transaction keyed by the
deposit's own transaction id.  The export read the original ``deposit`` row
and wrote it out like a live deposit, so re-importing the file brought the
voided deposit back.  Only live deposits belong in the file.
"""

from app.models.contacts import Customer


def _payment(client, customer_id, amount, when):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer_id,
            "date": when,
            "amount": amount,
            "method": "Check",
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text


def _pending(client):
    r = client.get("/api/deposits/pending")
    assert r.status_code == 200, r.text
    return r.json()


def _deposit(client, bank_id, when, reference):
    waiting = _pending(client)
    r = client.post(
        "/api/deposits",
        json={
            "deposit_to_account_id": bank_id,
            "date": when,
            "total": float(waiting[0]["amount"]),
            "reference": reference,
            "line_ids": [waiting[0]["transaction_line_id"]],
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["transaction_id"]


def test_iif_deposit_export_skips_voided_deposits(client, db_session, seed_accounts):
    bank = seed_accounts["1000"].id
    customer = Customer(name="Diner Two", is_active=True)
    db_session.add(customer)
    db_session.commit()

    _payment(client, customer.id, "40.00", "2026-09-05")
    voided_deposit = _deposit(client, bank, "2026-09-06", "DEP-VOID")
    r = client.post(f"/api/deposits/{voided_deposit}/void")
    assert r.status_code == 200, r.text

    _payment(client, customer.id, "25.00", "2026-09-07")
    _deposit(client, bank, "2026-09-08", "DEP-LIVE")

    text = client.get("/api/iif/export/deposits").text
    assert "DEP-LIVE" in text
    assert "DEP-VOID" not in text
