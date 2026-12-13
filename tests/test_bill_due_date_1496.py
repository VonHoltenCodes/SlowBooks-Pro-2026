"""A bill's due date set by hand (#1496).

Enter Bill, the bill's Edit form and Bill Quick Entry have a Due Date box,
filled from the date and terms until the person types their own. The API
keeps a due date it is sent, on create and on an edit, and works one out
from the terms when none is sent. A due date before the bill date is
refused with the sentence an invoice gets. The A/P aging reads the stored
date, so a hand-set one is what it ages by.
"""

from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/static/js"


def _vendor(client, name="Larkspur Paper Co", terms=None):
    body = {"name": name}
    if terms:
        body["terms"] = terms
    r = client.post("/api/vendors", json=body)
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
                "description": "Copier paper",
                "amount": 120,
                "line_order": 0,
            }
        ],
    }
    body.update(extra)
    return client.post("/api/bills", json=body)


def test_a_due_date_sent_on_create_is_kept(client, seed_accounts):
    v = _vendor(client)
    r = _bill(client, seed_accounts, v["id"], due_date="2026-10-20")
    assert r.status_code == 201, r.text
    assert r.json()["due_date"] == "2026-10-20"
    assert r.json()["terms"] == "Net 30"


def test_without_one_it_follows_the_terms(client, seed_accounts):
    v = _vendor(client, "Birchwood Supply", terms="Net 15")
    # the vendor's terms when none are sent
    r = _bill(client, seed_accounts, v["id"])
    vendors_terms = client.post(
        "/api/bills",
        json={
            "vendor_id": v["id"],
            "date": "2026-10-01",
            "bill_number": "BW-2",
            "lines": [
                {
                    "account_id": seed_accounts["6900"].id,
                    "amount": 10,
                    "line_order": 0,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["due_date"] == "2026-10-31"  # Net 30, as sent
    assert vendors_terms.status_code == 201, vendors_terms.text
    assert vendors_terms.json()["due_date"] == "2026-10-16"  # the vendor's Net 15
    # a null due date is the same as none
    r = _bill(client, seed_accounts, v["id"], due_date=None, bill_number="BW-3")
    assert r.status_code == 201 and r.json()["due_date"] == "2026-10-31"


def test_a_due_date_before_the_bill_date_is_refused(client, db_session, seed_accounts):
    from app.models.bills import Bill

    v = _vendor(client)
    r = _bill(client, seed_accounts, v["id"], due_date="2026-09-25")
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "The due date (Sep 25, 2026) is before the bill date (Oct 1, 2026). "
        "Pick a due date on or after the bill date."
    )
    assert db_session.query(Bill).count() == 0
    # due the day of the bill is fine
    r = _bill(client, seed_accounts, v["id"], due_date="2026-10-01")
    assert r.status_code == 201, r.text


def test_an_edit_keeps_the_due_date_it_sends(client, seed_accounts):
    v = _vendor(client)
    bill = _bill(client, seed_accounts, v["id"]).json()
    assert bill["due_date"] == "2026-10-31"
    url = f"/api/bills/{bill['id']}"

    # the due date alone
    r = client.put(url, json={"due_date": "2026-11-06"})
    assert r.status_code == 200, r.text
    assert r.json()["due_date"] == "2026-11-06"

    # with new terms and a new date, as the form sends them: the sent date wins
    r = client.put(
        url, json={"date": "2026-10-03", "terms": "Net 15", "due_date": "2026-11-13"}
    )
    assert r.status_code == 200, r.text
    assert (r.json()["date"], r.json()["due_date"]) == ("2026-10-03", "2026-11-13")

    # new terms with no due date: worked out from them, as before
    r = client.put(url, json={"terms": "Net 30"})
    assert r.status_code == 200 and r.json()["due_date"] == "2026-11-02"

    # a cleared due date is worked out from the terms too
    r = client.put(url, json={"due_date": "2026-11-20"})
    assert r.json()["due_date"] == "2026-11-20"
    r = client.put(url, json={"due_date": None})
    assert r.status_code == 200 and r.json()["due_date"] == "2026-11-02"

    # before the date the bill has after the edit: refused, nothing moves
    for change in (
        {"due_date": "2026-10-02"},
        {"date": "2026-12-01", "due_date": "2026-11-30"},
    ):
        r = client.put(url, json=change)
        assert r.status_code == 400, (change, r.text)
        assert "is before the bill date" in r.json()["detail"]
    after = client.get(url).json()
    assert (after["date"], after["due_date"]) == ("2026-10-03", "2026-11-02")


def test_the_aging_follows_a_hand_set_due_date(client, seed_accounts):
    v = _vendor(client, "Quarry Lane Tools")
    # Net 30 from Aug 1 is Aug 31: 26 days past due on Sep 26. Set by hand
    # to Oct 2, it is current.
    bill = _bill(
        client, seed_accounts, v["id"], date="2026-08-01", due_date="2026-10-02"
    ).json()

    def row():
        r = client.get("/api/reports/ap-aging?as_of_date=2026-09-26")
        assert r.status_code == 200, r.text
        body = r.json()
        rows = body["items"] if isinstance(body, dict) and "items" in body else body
        return next(
            x
            for x in (rows if isinstance(rows, list) else rows.values())
            if x["vendor_name"] == "Quarry Lane Tools"
        )

    assert Decimal(str(row()["current"])) == Decimal("120")
    assert Decimal(str(row()["over_30"])) == Decimal("0")
    # moved back to Aug 20 by hand: 37 days past due
    r = client.put(f"/api/bills/{bill['id']}", json={"due_date": "2026-08-20"})
    assert r.status_code == 200, r.text
    assert Decimal(str(row()["current"])) == Decimal("0")
    assert Decimal(str(row()["over_60"])) == Decimal("120")


def test_quick_entry_saves_each_bill_with_its_own_due_date(client, seed_accounts):
    """Bill Quick Entry's save is a POST /api/bills per bill with the Due Date
    box's value: a stack keyed one after another, each with its own date
    or none (the terms then)."""
    v = _vendor(client, "Fernhill Linen")
    sent = [
        ("FL-1", "2026-10-15"),
        ("FL-2", "2026-10-15"),
        ("FL-3", None),
    ]
    for number, due in sent:
        r = client.post(
            "/api/bills",
            json={
                "vendor_id": v["id"],
                "bill_number": number,
                "date": "2026-10-01",
                "due_date": due,
                "terms": "Net 30",
                "lines": [
                    {
                        "account_id": seed_accounts["6900"].id,
                        "description": "Linen service",
                        "amount": 55,
                        "line_order": 0,
                    }
                ],
            },
        )
        assert r.status_code == 201, r.text
        assert r.json()["due_date"] == (due or "2026-10-31")


def test_the_forms_send_the_due_date_box():
    """The three forms draw the shared box and send what it holds."""
    bills = (JS / "bills.js").read_text(encoding="utf-8")
    bqe = (JS / "bill_quick_entry.js").read_text(encoding="utf-8")
    invoices = (JS / "invoices.js").read_text(encoding="utf-8")
    terms = (JS / "payment_terms.js").read_text(encoding="utf-8")
    assert "PaymentTerms.dueHtml('bill-due-date'," in bills
    assert "due_date: form.due_date ? (form.due_date.value || null) : null," in bills
    assert "PaymentTerms.dueHtml('bqe-due-date', ''," in bqe
    assert "due_date: form.due_date ? (form.due_date.value || null) : null," in bqe
    assert "PaymentTerms.dueHtml('invoice-due-date'," in invoices
    # a labelled box, its state said under it
    assert '<label for="${id}">Due Date</label>' in terms
    assert 'aria-describedby="${id}-how"' in terms
