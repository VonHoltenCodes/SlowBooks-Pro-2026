"""What a lease bills (#1631, app/services/leases.py): never a tenant twice,
never one tenant another's rent, and never silently nothing."""

# ruff: noqa: F811 (building is a fixture, imported)

import shutil
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest


from app.models.invoices import Invoice
from app.models.recurring import RecurringInvoice
from app.services.recurring_service import generate_due_invoices
from app.services.scheduler import catch_up_recurring
from tests.test_leases_rent_roll import (  # noqa: F401
    _customer,
    _item,
    _lease,
    building,
)

D = date
ROOT = Path(__file__).resolve().parents[1]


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
    made, _skipped = catch_up_recurring(db, through)
    return [db.get(Invoice, i) for i in made]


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


# -- the lease's own lines --------------------------------------------------


def _lines(db, lease):
    rec = _schedule(db, lease)
    return [(ln.lease_role, ln.item_id, ln.rate) for ln in rec.lines]


def test_a_changed_or_cleared_item_changes_its_line_and_adds_none(
    client, building, db_session
):
    rent, cam = building["rent"]["id"], building["cam"]["id"]
    base, taxes = _item(client, "Base rent"), _item(client, "Tax recoveries")
    le = _billed(client, building, monthly_recoveries="200.00")
    assert _lines(db_session, le) == [
        ("rent", rent, 1000),
        ("recoveries", cam, 200),
    ]
    _put(client, le, rent_item_id=base["id"])
    _put(client, le, recoveries_item_id=taxes["id"])
    assert _lines(db_session, le) == [
        ("rent", base["id"], 1000),
        ("recoveries", taxes["id"], 200),
    ]
    # swapped in one save, each still once
    _put(client, le, rent_item_id=taxes["id"], recoveries_item_id=base["id"])
    assert _lines(db_session, le) == [
        ("rent", taxes["id"], 1000),
        ("recoveries", base["id"], 200),
    ]
    # set up again: the same schedule, the same lines
    _ok(client.post(f"/api/leases/{le['id']}/billing", json={}))
    assert len(_lines(db_session, le)) == 2
    _put(client, le, monthly_recoveries="0", recoveries_item_id=None)
    assert _lines(db_session, le) == [("rent", taxes["id"], 1000)]
    assert _bills(_run(db_session, D(2027, 1, 1))) == [
        (D(2027, 1, 1), Decimal("1000.00"))
    ]


def test_a_charge_with_no_item_waits_and_says_so(client, building, db_session):
    """Clearing the rent item takes its line away. What is left is not billed
    as if it were the month's bill, and no month is lost."""
    le = _billed(client, building, monthly_recoveries="200.00")
    now = _put(client, le, rent_item_id=None)
    assert [role for role, *_ in _lines(db_session, le)] == ["recoveries"]
    assert "rent to bill and no rent item" in now["billing_problem"]
    skipped = []
    assert generate_due_invoices(db_session, D(2027, 2, 1), skipped=skipped) == []
    assert "no rent item" in skipped[0]["message"]
    now = _put(client, le, rent_item_id=building["rent"]["id"])
    assert now["billing_problem"] is None
    assert _bills(_run(db_session, D(2027, 2, 1))) == [
        (D(2027, 1, 1), Decimal("1200.00")),
        (D(2027, 2, 1), Decimal("1200.00")),
    ]


def test_an_edit_of_the_recurring_invoice_keeps_the_leases_lines(
    client, building, db_session
):
    le = _billed(client, building, monthly_recoveries="200.00")
    url = f"/api/recurring/{le['recurring_invoice_id']}"
    rec = _ok(client.get(url))
    assert rec["lease_id"] == le["id"]
    keep = ("item_id", "description", "quantity", "rate", "is_taxable")
    lines = [{k: ln[k] for k in keep} for ln in rec["lines"]]
    parking = {
        "item_id": building["rent"]["id"],
        "description": "Parking",
        "quantity": 1,
        "rate": 40,
        "is_taxable": False,
    }
    # their words and a line of the bookkeeper's own, on the rent item even
    lines[0]["description"] = "Rent, due on the 1st"
    rec = _ok(client.put(url, json={"lines": [*lines, parking]}))
    assert [ln["lease_role"] for ln in rec["lines"]] == ["rent", "recoveries", None]
    _put(client, le, monthly_rent="1100.00")
    made = _run(db_session, D(2027, 1, 1))
    assert [(ln.description, ln.amount) for ln in made[0].lines] == [
        ("Rent, due on the 1st", Decimal("1100.00")),
        ("Recoveries (CAM, taxes, insurance)", Decimal("200.00")),
        ("Parking", Decimal("40.00")),
    ]
    # the amounts are the lease's, and its lines stay
    lines[0]["rate"] = 1
    for bad in ([*lines, parking], [parking]):
        r = client.put(url, json={"lines": bad})
        assert r.status_code == 409 and "comes from the lease" in r.json()["detail"]


def test_a_changed_unit_is_said_on_the_bill(client, building, db_session):
    le = _billed(client, building, unit="Bay 1")
    _put(client, le, unit="Bay 2")
    made = _run(db_session, D(2027, 1, 1))
    assert made[0].lines[0].description == "Rent — Bay 2"
    assert made[0].notes == "Lease — Bay 2"


# -- a tenant holding over --------------------------------------------------


def test_a_tenant_past_the_term_is_billed_until_somebody_ends_it(
    client, building, db_session
):
    le = _billed(client, building, end_date="2027-02-28")
    months = [D(2027, m, 1) for m in range(1, 6)]
    assert [i.date for i in _run(db_session, D(2027, 5, 1))] == months
    roll = _ok(client.get("/api/leases/rent-roll", params={"as_of": "2027-05-15"}))
    row = roll["properties"][0]["leases"][0]
    assert (row["status"], row["status_label"]) == ("holdover", "Holding over")
    assert row["billing_active"] and row["billing_next_due"] == "2027-06-01"
    assert roll["totals"]["holding_over"] == 1
    # said on the CSV too
    csv = client.get(
        "/api/leases/rent-roll", params={"as_of": "2027-05-15", "format": "csv"}
    )
    assert "Holding over" in csv.text
    _put(client, le, move_out_date="2027-05-31")
    assert _run(db_session, D(2027, 12, 1)) == []


def test_billing_can_be_set_up_for_a_tenant_already_holding_over(
    client, building, db_session
):
    _billed(
        client,
        building,
        first_due="2027-06-01",
        start_date="2026-01-01",
        end_date="2026-12-31",
    )
    assert [i.date for i in _run(db_session, D(2027, 6, 1))] == [D(2027, 6, 1)]


# -- renewal ----------------------------------------------------------------


def test_a_renewed_lease_goes_on_billing(client, building, db_session):
    le = _billed(client, building, end_date="2027-02-28")
    assert len(_run(db_session, D(2027, 2, 1))) == 2
    renewed = _put(
        client,
        le,
        end_date="2028-02-29",
        steps=[{"effective_date": "2027-03-01", "monthly_rent": "1050.00"}],
    )
    assert renewed["billing_state"] == "active"
    assert renewed["billing_notes"] == []
    assert _bills(_run(db_session, D(2027, 4, 1))) == [
        (D(2027, 3, 1), Decimal("1050.00")),
        (D(2027, 4, 1), Decimal("1050.00")),
    ]


def test_a_lease_that_had_ended_bills_again_when_it_is_renewed(
    client, building, db_session
):
    """The run makes a schedule past its end inactive; clearing the move-out
    left it so, and nothing was billed again."""
    le = _billed(client, building, move_out_date="2027-01-31")
    assert len(_run(db_session, D(2027, 3, 1))) == 1
    assert not _schedule(db_session, le).is_active
    now = _ok(client.get(f"/api/leases/{le['id']}"))
    assert now["billing_state"] == "ended" and now["billing_next_due"] is None
    # it is not made Active on the Recurring page over the lease's head
    r = client.put(
        f"/api/recurring/{le['recurring_invoice_id']}", json={"is_active": True}
    )
    assert r.status_code == 409 and "on the lease" in r.json()["detail"]
    renewed = _put(client, le, move_out_date=None, end_date="2028-01-31")
    assert renewed["billing_state"] == "active"
    assert "next bill is dated February 1, 2027" in renewed["billing_notes"][0]
    assert [i.date for i in _run(db_session, D(2027, 3, 1))] == [
        D(2027, 2, 1),
        D(2027, 3, 1),
    ]


def test_a_renewal_that_bills_nothing_says_why(client, building, db_session):
    le = _billed(client, building, end_date="2027-02-28")
    url = f"/api/recurring/{le['recurring_invoice_id']}"
    _ok(client.put(url, json={"is_active": False}))
    paused = _put(client, le, end_date="2028-02-29")
    assert paused["billing_state"] == "paused"
    assert "paused, so nothing is billed" in paused["billing_notes"][0]
    _ok(client.delete(url))
    unbilled = _put(client, le, end_date="2029-02-28")
    assert "no monthly bill" in unbilled["billing_notes"][0]
    # a save that leaves the term alone says nothing
    assert _put(client, le, notes="Two keys")["billing_notes"] == []


# -- nothing before the lease starts ----------------------------------------


def test_nothing_is_billed_for_a_date_before_the_start(client, building, db_session):
    le = _lease(
        client,
        customer_id=building["tenants"]["Acme Fence"]["id"],
        start_date="2027-03-01",
        monthly_rent="1000.00",
        rent_item_id=building["rent"]["id"],
    )
    url = f"/api/leases/{le['id']}/billing"
    r = client.post(url, json={"first_due": "2027-01-01"})
    assert r.status_code == 422 and "before the lease starts" in r.json()["detail"]
    le = _ok(client.post(url, json={}))
    assert le["billing_next_due"] == "2027-03-01"
    assert _run(db_session, D(2027, 2, 28)) == []
    # nor by dating the invoice back
    r = client.post(
        f"/api/recurring/{le['recurring_invoice_id']}/generate?dated=2027-02-01"
    )
    assert r.status_code == 409 and "from its start" in r.json()["detail"]


def test_a_changed_start_moves_a_first_bill_not_yet_made(client, building, db_session):
    le = _billed(client, building, start_date="2027-02-01")
    # later, then earlier: the first bill is the start's each time
    assert _put(client, le, start_date="2027-04-01")["billing_next_due"] == "2027-04-01"
    assert _put(client, le, start_date="2027-03-01")["billing_next_due"] == "2027-03-01"
    # back over years already past: they are named, not all billed at once
    old = _put(client, le, start_date="2020-01-01")
    assert old["billing_next_due"] >= date.today().replace(day=1).isoformat()
    assert old["billing_notes"][0].startswith("January 1, 2020 through")
    assert old["unbilled"] is None
    le = _billed(client, building, tenant="Corner Auto", start_date="2027-03-01")
    _put(client, old, move_out_date="2020-01-31")
    assert [i.date for i in _run(db_session, D(2027, 4, 1))] == [
        D(2027, 3, 1),
        D(2027, 4, 1),
    ]


# -- part-months, by the day ------------------------------------------------


def _amounts(invoices):
    return [(i.date.isoformat(), str(i.total)) for i in invoices]


def test_the_first_and_the_last_part_month_are_billed_by_the_day(
    client, building, db_session
):
    le = _billed(
        client,
        building,
        start_date="2027-01-10",
        end_date="2027-03-20",
        monthly_recoveries="310.00",
        unit="Bay 1",
    )
    made = _run(db_session, D(2027, 3, 15))
    assert _amounts(made) == [
        ("2027-01-10", "929.68"),  # 22 of 31 days: 709.68 and 220.00
        ("2027-02-01", "1310.00"),
        ("2027-03-01", "845.16"),  # 20 of 31 days: 645.16 and 200.00
    ]
    assert [(ln.description, str(ln.amount)) for ln in made[0].lines] == [
        ("Rent — Bay 1 (January 10 to 31, 2027)", "709.68"),
        ("Recoveries (CAM, taxes, insurance) (January 10 to 31, 2027)", "220.00"),
    ]
    assert made[1].lines[0].description == "Rent — Bay 1"
    # still in the day after the term: the rest of March, and the two bills
    # of the month come to the month's rent
    rest = _run(db_session, D(2027, 4, 1))
    assert _amounts(rest) == [("2027-03-21", "464.84"), ("2027-04-01", "1310.00")]
    assert made[2].total + rest[0].total == Decimal("1310.00")
    # each books what it bills
    from app.models.transactions import Transaction

    for inv in made + rest:
        entry = db_session.get(Transaction, inv.transaction_id)
        assert sum(ln.debit for ln in entry.lines) == inv.total
    assert le["prorate"] is True


def test_the_move_out_day_is_the_last_one_billed(client, building, db_session):
    # moved out on the last of the month: the whole month
    le = _billed(client, building, move_out_date="2027-02-28")
    assert _amounts(_run(db_session, D(2027, 6, 1))) == [
        ("2027-01-01", "1000.00"),
        ("2027-02-01", "1000.00"),
    ]
    # part way through one: its days
    _put(client, le, move_out_date="2027-03-10")
    assert _amounts(_run(db_session, D(2027, 6, 1))) == [("2027-03-01", "322.58")]


def test_a_lease_that_is_not_prorated_owes_whole_months(client, building, db_session):
    _billed(
        client,
        building,
        start_date="2027-01-10",
        end_date="2027-02-28",
        move_out_date="2027-03-20",
        prorate=False,
    )
    assert _amounts(_run(db_session, D(2027, 6, 1))) == [
        ("2027-01-10", "1000.00"),
        ("2027-02-01", "1000.00"),
        ("2027-03-01", "1000.00"),
    ]


def test_a_rent_step_inside_a_month_is_billed_from_its_day(
    client, building, db_session
):
    _billed(
        client,
        building,
        steps=[{"effective_date": "2027-04-16", "monthly_rent": "1300.00"}],
    )
    made = _run(db_session, D(2027, 5, 1))
    assert _amounts(made)[2:] == [
        ("2027-03-01", "1000.00"),
        ("2027-04-01", "1150.00"),  # 15 days at each
        ("2027-05-01", "1300.00"),
    ]
    assert made[3].lines[0].description == "Rent (rent changes April 16, 2027)"


def test_every_day_is_billed_once_whatever_the_dates():
    """Across starts, term ends and steps on any day, the bills run end to end
    and each calendar month's bills come to that month's own rent."""
    from datetime import timedelta

    from app.models.leases import Lease, LeaseRentStep
    from app.services import leases as svc

    for day in range(1, 29):
        for end in (D(2028, 2, day), D(2027, 12, 31), None):
            lease = Lease(
                start_date=D(2027, 11, day),
                end_date=end,
                monthly_rent=Decimal("987.65"),
                monthly_recoveries=Decimal("123.45"),
                prorate=True,
            )
            lease.steps = [
                LeaseRentStep(
                    effective_date=D(2028, 1, 15), monthly_rent=Decimal("1001.01")
                )
            ]
            on, covered, months = lease.start_date, [], {}
            while on < D(2028, 6, 1):
                b = svc.bill_on(lease, on)
                assert b.first_day == on and b.last_day >= on
                covered.append((b.first_day, b.last_day))
                month = on.replace(day=1)
                months[month] = months.get(month, 0) + b.rent
                lease.billed_through = b.last_day
                on = b.next_due
            for (_, last), (first, _) in zip(covered, covered[1:]):
                assert first == last + timedelta(days=1)
            assert months[D(2027, 12, 1)] == Decimal("987.65")
            assert months[D(2028, 1, 1)] == Decimal("994.98")  # 14 and 17 days
            for m in (2, 3, 4, 5):
                assert months[D(2028, m, 1)] == Decimal("1001.01")


def test_months_of_free_rent_are_passed_and_the_next_paid_one_is_billed(
    client, building, db_session
):
    """A $0.00 schedule kept its date, so the months after free rent were
    never billed."""
    le = _billed(
        client,
        building,
        monthly_rent="0",
        steps=[{"effective_date": "2027-03-01", "monthly_rent": "1000.00"}],
    )
    assert _amounts(_run(db_session, D(2027, 4, 1))) == [
        ("2027-03-01", "1000.00"),
        ("2027-04-01", "1000.00"),
    ]
    assert _schedule(db_session, le).invoices_created == 2


def test_the_first_bill_of_a_tenant_already_in(client, building, db_session):
    le = _billed(client, building, start_date="2025-01-01", first_due="2027-05-20")
    # May whole, dated the day asked, then the 1st of every month
    assert le["billed_through"] == "2027-04-30" and le["unbilled"] is None
    assert _amounts(_run(db_session, D(2027, 6, 1))) == [
        ("2027-05-20", "1000.00"),
        ("2027-06-01", "1000.00"),
    ]


def test_months_a_pause_skipped_are_said(client, building, db_session):
    le = _billed(client, building, start_date="2026-01-01")
    _run(db_session, D(2026, 1, 1))
    url = f"/api/recurring/{le['recurring_invoice_id']}"
    _ok(client.put(url, json={"is_active": False}))
    _ok(client.put(url, json={"is_active": True}))
    now = _ok(client.get(f"/api/leases/{le['id']}"))
    assert now["unbilled"].startswith("Not billed: February 1, 2026 through")
    assert now["billing_next_due"].endswith("-01")


def test_an_edit_that_changes_what_is_already_billed_says_so(
    client, building, db_session
):
    le = _billed(client, building)
    _run(db_session, D(2027, 3, 1))
    more = _put(client, le, monthly_rent="900.00")["billing_notes"]
    assert "through March 31, 2027, stay as they are" in more[0]
    assert "more than the lease now says. Enter a credit memo" in more[0]
    less = _put(client, le, monthly_rent="1000.00")["billing_notes"]
    assert "Enter an invoice for the difference" in less[0]
    assert (
        "credit memo"
        in _put(client, le, move_out_date="2027-03-10")["billing_notes"][0]
    )
    # a change ahead of the bills made says nothing
    le = _put(client, le, move_out_date=None)
    ahead = [{"effective_date": "2027-04-01", "monthly_rent": "1100.00"}]
    assert _put(client, le, steps=ahead)["billing_notes"] == []


def test_the_form_shows_the_first_and_the_last_bill(client, building):
    url = "/api/leases/billing-preview"
    body = {
        "start_date": "2027-01-10",
        "end_date": "2028-02-15",
        "monthly_rent": "1000.00",
        "monthly_recoveries": "310.00",
        "steps": [{"effective_date": "2028-01-01", "monthly_rent": "1100.00"}],
    }
    p = _ok(client.post(url, json=body))
    first, last = p["first"], p["last"]
    assert (first["days"], first["month_days"], first["total"]) == (22, 31, "929.68")
    assert (first["first_day"], first["last_day"]) == ("2027-01-10", "2027-01-31")
    # 15 of the 29 days of February 2028
    assert (last["days"], last["month_days"], last["rent"]) == (15, 29, "568.97")
    whole = _ok(client.post(url, json={**body, "prorate": False}))
    assert whole["first"]["total"] == "1310.00" and not whole["first"]["part_month"]
    # in and out in one month: one bill, both first and last
    short = _ok(client.post(url, json={**body, "end_date": "2027-01-19", "steps": []}))
    assert short["first"] == short["last"] and short["first"]["days"] == 10
    assert _ok(client.post(url, json={**body, "end_date": None}))["last"] is None
    r = client.post(url, json={**body, "end_date": "2026-12-31"})
    assert r.status_code == 422
    assert client.get("/api/leases").json() == []


# -- nothing after the lease ends -------------------------------------------


def test_no_month_is_billed_for_a_move_out_on_its_first_day(
    client, building, db_session
):
    """A whole month was billed on the move-out day."""
    by_day = _billed(client, building, move_out_date="2027-03-01")
    made = _run(db_session, D(2027, 6, 1))
    assert _amounts(made)[2:] == [("2027-03-01", "32.26")]  # that one day
    assert by_day["id"]
    whole = _billed(
        client,
        building,
        tenant="Corner Auto",
        prorate=False,
        move_out_date="2027-03-01",
    )
    assert _amounts(_run(db_session, D(2027, 6, 1))) == [
        ("2027-01-01", "1000.00"),
        ("2027-02-01", "1000.00"),
    ]
    p = _ok(
        client.post(
            "/api/leases/billing-preview",
            json={
                "start_date": "2027-01-01",
                "move_out_date": "2027-03-01",
                "monthly_rent": "1000.00",
                "prorate": False,
            },
        )
    )
    assert p["last"]["last_day"] == "2027-02-28"
    now = _ok(client.get(f"/api/leases/{whole['id']}"))
    assert now["billing_state"] == "ended"


def test_a_move_out_entered_after_the_months_bill_is_not_billed_on_and_says_so(
    client, building, db_session
):
    le = _billed(client, building)
    _run(db_session, D(2027, 3, 1))
    out = _put(client, le, move_out_date="2027-03-10")
    assert out["billing_state"] == "ended"
    assert "Enter a credit memo" in out["billing_notes"][0]
    assert _run(db_session, D(2027, 6, 1)) == []
    # and it can't be set up for a day after the tenant left
    gone = _lease(
        client,
        customer_id=building["tenants"]["Corner Auto"]["id"],
        start_date="2027-01-01",
        monthly_rent="1000.00",
        rent_item_id=building["rent"]["id"],
        move_out_date="2027-03-10",
    )
    r = client.post(
        f"/api/leases/{gone['id']}/billing", json={"first_due": "2027-03-11"}
    )
    assert r.status_code == 409 and "nothing to bill" in r.json()["detail"]


# -- a tenant with two leases -----------------------------------------------


def test_a_tenant_with_two_leases_owes_once_and_each_lease_shows_its_own(
    client, building, db_session
):
    _billed(client, building, unit="Bay 1")
    _billed(client, building, unit="Bay 2", monthly_rent="400.00")
    _billed(client, building, tenant="Corner Auto", monthly_rent="50.00")
    _run(db_session, D(2027, 2, 1))
    # an invoice of the tenant's that is no lease's
    _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": building["tenants"]["Acme Fence"]["id"],
                "date": "2027-02-05",
                "tax_rate": 0,
                "lines": [{"description": "Key", "quantity": 1, "rate": 25}],
            },
        ),
        201,
    )
    ask = {"as_of": "2027-02-10"}
    roll = _ok(client.get("/api/leases/rent-roll", params=ask))
    rows = {
        (r["tenant_name"], r["unit"]): (r["balance"], r["tenant_balance"])
        for r in roll["properties"][0]["leases"]
    }
    assert rows == {
        ("Acme Fence", "Bay 1"): ("2000.00", "2825.00"),
        ("Acme Fence", "Bay 2"): ("800.00", "2825.00"),
        ("Corner Auto", None): ("100.00", "100.00"),
    }
    for totals in (roll["totals"], roll["properties"][0]["totals"]):
        assert (totals["balance"], totals["other_balance"]) == ("2925.00", "25.00")
    text = client.get("/api/leases/rent-roll", params={**ask, "format": "csv"}).text
    last = [line.split(",") for line in text.strip().splitlines()[-2:]]
    assert [(r[0], r[-1]) for r in last] == [
        ("Not on a listed lease", "25.00"),
        ("Total in place", "2925.00"),
    ]
    assert len({len(r) for r in last}) == 1


# -- rent per square foot ---------------------------------------------------


def test_a_lease_with_no_square_feet_is_left_out_of_the_rent_per_foot(client, building):
    for tenant, feet, rent in (
        ("Acme Fence", "1000", "1000.00"),
        ("Corner Auto", None, "5000.00"),
    ):
        _lease(
            client,
            customer_id=building["tenants"][tenant]["id"],
            start_date="2027-01-01",
            monthly_rent=rent,
            square_feet=feet,
        )
    roll = _ok(client.get("/api/leases/rent-roll", params={"as_of": "2027-02-01"}))
    own = [r["annual_rent_per_sf"] for r in roll["properties"][0]["leases"]]
    assert sorted(own, key=str) == ["12.00", None]
    # 12,000.00 a year over 1,000 square feet; it said 72.00
    assert roll["totals"]["annual_rent_per_sf"] == "12.00"
    assert roll["totals"]["annual_rent"] == "72000.00"


# -- the form's yearly steps ------------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_annual_steps_skip_no_year():
    probe = ROOT / "tests" / "js" / "lease_annual_steps_1631.test.cjs"
    out = subprocess.run(
        ["node", "--test", str(probe)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr


def test_a_february_29_lease_bills_each_years_step(client, building, db_session):
    _billed(
        client,
        building,
        first_due="2029-01-01",
        start_date="2028-02-29",
        end_date="2030-02-28",
        steps=[{"effective_date": "2029-02-28", "monthly_rent": "1100.00"}],
    )
    assert _amounts(_run(db_session, D(2029, 3, 1)))[1:] == [
        ("2029-02-01", "1003.57"),  # 27 days at 1,000.00 and one at 1,100.00
        ("2029-03-01", "1100.00"),
    ]
