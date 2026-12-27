"""What a lease bills (#1631, app/services/leases.py): never a tenant twice,
never one tenant another's rent, and never silently nothing."""

# ruff: noqa: F811 (building is a fixture, imported)

from datetime import date
from decimal import Decimal


from app.models.invoices import Invoice
from app.models.recurring import RecurringInvoice
from app.services.recurring_service import generate_due_invoices
from tests.test_leases_rent_roll import (  # noqa: F401
    _customer,
    _lease,
    building,
)

D = date


def _ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _billed(client, building, first_due=None, tenant="Acme Fence", **over):
    """A lease with its monthly billing set up: $1,000.00 rent."""
    body = {
        "customer_id": building["tenants"][tenant]["id"],
        "start_date": "2027-01-01",
        "monthly_rent": "1000.00",
        "rent_item_id": building["rent"]["id"],
        "recoveries_item_id": building["cam"]["id"],
        **over,
    }
    le = _lease(client, **body)
    due = {"first_due": first_due or body["start_date"]}
    return _ok(client.post(f"/api/leases/{le['id']}/billing", json=due))


def _run(db, through):
    """The recurring run on `through`, caught up; the invoices it made."""
    made = []
    while True:
        ids = generate_due_invoices(db, as_of=through)
        if not ids:
            return [db.get(Invoice, i) for i in made]
        made += ids


def _bills(invoices):
    return [(i.date, i.total) for i in invoices]


def _put(client, lease, **changes):
    return _ok(client.put(f"/api/leases/{lease['id']}", json=changes))


def _schedule(db, lease):
    db.expire_all()
    return db.get(RecurringInvoice, lease["recurring_invoice_id"])


# -- the tie between a lease and its recurring invoice ----------------------


def test_deleting_the_schedule_leaves_the_lease_unbilled_not_tied_to_the_next(
    client, building, db_session
):
    """SQLite gives a deleted row's id to the next one: another customer's
    new recurring invoice was taken for the lease's, and billed the rent."""
    le = _billed(client, building)
    _ok(client.delete(f"/api/recurring/{le['recurring_invoice_id']}"))
    other = _customer(client, "Harbor Supply")
    rec = _ok(
        client.post(
            "/api/recurring",
            json={
                "customer_id": other["id"],
                "frequency": "monthly",
                "start_date": "2027-01-01",
                "lines": [
                    {"item_id": building["rent"]["id"], "quantity": 1, "rate": 50}
                ],
                "tax_rate": 0,
            },
        ),
        201,
    )
    assert rec["id"] == le["recurring_invoice_id"]  # the id came round again
    now = _ok(client.get(f"/api/leases/{le['id']}"))
    assert now["recurring_invoice_id"] is None and not now["billing_active"]
    _put(client, le, monthly_rent="2000.00")
    made = _run(db_session, D(2027, 1, 1))
    assert [(i.customer_id, i.total) for i in made] == [(other["id"], Decimal("50.00"))]
    # and billing can be set up again
    again = _ok(
        client.post(f"/api/leases/{le['id']}/billing", json={"first_due": "2027-01-01"})
    )
    assert again["recurring_invoice_id"] != rec["id"]
    assert [i.customer_id for i in _run(db_session, D(2027, 1, 1))] == [
        le["customer_id"]
    ]


def test_a_schedule_naming_another_tenants_lease_bills_nobody(
    client, building, db_session
):
    le = _billed(client, building)
    rec = _schedule(db_session, le)
    rec.customer_id = building["tenants"]["Corner Auto"]["id"]
    db_session.commit()
    skipped = []
    assert generate_due_invoices(db_session, D(2027, 1, 1), skipped=skipped) == []
    assert "no longer this customer's" in skipped[0]["message"]
    # nor one whose lease is gone
    rec.lease_id = 999
    db_session.commit()
    r = client.post(f"/api/recurring/{rec.id}/generate")
    assert r.status_code == 409 and "Set up billing" in r.json()["detail"]
    assert db_session.query(Invoice).count() == 0


def test_a_lease_that_has_billed_is_not_given_to_another_tenant(
    client, building, db_session
):
    le = _billed(client, building)
    other = building["tenants"]["Corner Auto"]["id"]
    # entered for the wrong tenant, nothing billed yet: corrected in place
    moved = _put(client, le, customer_id=other)
    assert moved["customer_id"] == other
    assert [i.customer_id for i in _run(db_session, D(2027, 1, 1))] == [other]
    r = client.put(f"/api/leases/{le['id']}", json={"customer_id": le["customer_id"]})
    assert r.status_code == 409 and "already billed its tenant" in r.json()["detail"]


def test_deleting_a_lease_takes_a_schedule_that_never_billed_and_frees_one_that_did(
    client, building, db_session
):
    never = _billed(client, building)
    r = client.delete(f"/api/leases/{never['id']}")
    assert r.status_code == 409  # running
    url = f"/api/recurring/{never['recurring_invoice_id']}"
    _ok(client.put(url, json={"is_active": False}))
    _ok(client.delete(f"/api/leases/{never['id']}"), 204)
    assert client.get(url).status_code == 404

    billed = _billed(client, building, tenant="Corner Auto")
    _run(db_session, D(2027, 1, 1))
    url = f"/api/recurring/{billed['recurring_invoice_id']}"
    _ok(client.put(url, json={"is_active": False}))
    _ok(client.delete(f"/api/leases/{billed['id']}"), 204)
    rec = _schedule(db_session, billed)
    assert rec.lease_id is None and not rec.is_active
    assert [ln.lease_role for ln in rec.lines] == [None]
    # the next lease, on the same id, is not taken for the old one's
    new = _lease(
        client,
        customer_id=billed["customer_id"],
        start_date="2027-06-01",
        monthly_rent="5.00",
    )
    assert new["recurring_invoice_id"] is None


def test_how_often_and_until_when_a_leases_schedule_bills_is_the_leases(
    client, building
):
    le = _billed(client, building)
    url = f"/api/recurring/{le['recurring_invoice_id']}"
    for change in ({"frequency": "weekly"}, {"end_date": "2027-05-01"}):
        r = client.put(url, json=change)
        assert r.status_code == 409 and "Change the lease" in r.json()["detail"], change
    # what it has already, and what is the schedule's own, are taken
    same = {"frequency": "monthly", "end_date": None, "notes": "Paid by check"}
    assert _ok(client.put(url, json=same))["notes"] == "Paid by check"
