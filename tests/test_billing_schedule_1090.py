"""Billing schedule (#1090): a customer's purchase order billed in milestones.

A job on every company type can carry one billing schedule: the PO number
and value, and the milestones it is invoiced in, each a percent of the PO
value or a fixed amount, waiting on an event marked complete by hand or on a
date. A ready milestone is invoiced on its own, once; the schedule keeps
what is invoiced, paid, unpaid and left to bill, and never bills past the PO
value. A job uses one billing tool: a billing schedule, or a schedule of
values billed on pay applications.
"""

import json
import re
import secrets
import shutil
import sqlite3
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.models.audit import AuditLog
from app.models.billing_schedules import BillingMilestone, BillingSchedule

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"

# made at run time: no password, even a made-up one, is written in this repo
_PW0 = secrets.token_urlsafe(9) + "-Aa1!"

requires_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)

ORDER = {"description": "25% upon order", "percent": 25, "due_date": "2026-01-05"}
DRAWINGS = {
    "description": "25% upon drawing approval",
    "percent": "25",
    "event": "Drawing approval",
}
DELIVERY = {
    "description": "Balance upon delivery",
    "amount": "20000.00",
    "event": "Delivery",
    "due_date": "2030-06-30",
}


# ── Helpers ─────────────────────────────────────────────────────────────


def _sign_in(client, username, password):
    """Sign the client in as someone else."""
    r = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert r.status_code == 200, r.text


def _job(client, customer_id, name="Switchgear order", **extra):
    r = client.post(
        "/api/jobs", json={"customer_id": customer_id, "name": name, **extra}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _schedule(client, job_id, milestones=None, status=201, **extra):
    body = {
        "job_id": job_id,
        "po_number": "PO-4410",
        "po_date": "2026-01-02",
        "total_amount": "40000.00",
        "milestones": [ORDER, DRAWINGS, DELIVERY] if milestones is None else milestones,
        **extra,
    }
    r = client.post("/api/billing-schedules", json=body)
    assert r.status_code == status, r.text
    return r.json()


def _by_no(schedule):
    return {m["line_no"]: m for m in schedule["milestones"]}


def _complete(client, s, m, on="2026-02-10", status=200):
    r = client.post(
        f"/api/billing-schedules/{s['id']}/milestones/{m['id']}/complete",
        json={"completed_on": on},
    )
    assert r.status_code == status, r.text
    return r.json()


def _invoice(client, s, m, status=201, **body):
    r = client.post(
        f"/api/billing-schedules/{s['id']}/milestones/{m['id']}/invoice",
        json={"date": "2026-02-11", **body},
    )
    assert r.status_code == status, r.text
    return r.json()


@pytest.fixture
def books(client, seed_accounts, seed_customer):
    return client


# ── the schedule and its milestones ─────────────────────────────────


def test_a_business_company_makes_a_schedule_with_percent_and_fixed_milestones(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    assert s["po_number"] == "PO-4410" and s["po_date"] == "2026-01-02"
    assert s["job_id"] == job["id"] and s["customer_id"] == seed_customer.id
    rows = _by_no(s)
    assert [rows[n]["amount"] for n in (1, 2, 3)] == [10000.0, 10000.0, 20000.0]
    assert [rows[n]["percent"] for n in (1, 2, 3)] == [25.0, 25.0, None]
    # a date with no event that has arrived is ready; an event waits to be
    # marked complete, whatever date it is expected on
    assert [rows[n]["status"] for n in (1, 2, 3)] == ["ready", "pending", "pending"]
    assert s["total_amount"] == 40000.0
    assert s["scheduled"] == 40000.0 and s["unscheduled"] == 0.0
    assert s["invoiced"] == 0.0 and s["unbilled"] == 40000.0
    assert s["ready"] == 10000.0 and s["paid"] == 0.0 and s["unpaid"] == 0.0
    # read back, alone and in the job's list
    assert books.get(f"/api/billing-schedules/{s['id']}").json() == s
    listed = books.get(f"/api/billing-schedules?job_id={job['id']}").json()
    assert listed == [s]


@pytest.mark.parametrize("company_type", ["business", "construction", "nonprofit"])
def test_every_company_type_has_it(books, seed_customer, company_type):
    r = books.put("/api/settings", json={"company_type": company_type})
    assert r.status_code == 200, r.text
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    assert books.get(f"/api/billing-schedules?job_id={job['id']}").json() == [s]


def test_a_percent_milestone_rounds_half_up_to_the_cent(books, seed_customer):
    job = _job(books, seed_customer.id)
    third = {"description": "A third", "percent": "33.3333"}
    s = _schedule(
        books, job["id"], [third, {**third, "description": "B"}], total_amount="100.01"
    )
    # 100.01 x 33.3333% = 33.336633...
    assert [m["amount"] for m in s["milestones"]] == [33.34, 33.34]
    assert s["scheduled"] == 66.68 and s["unscheduled"] == 33.33


def test_the_milestones_never_add_up_to_more_than_the_po_value(books, seed_customer):
    job = _job(books, seed_customer.id)
    over = [ORDER, DRAWINGS, {**DELIVERY, "amount": "20000.01"}]
    r = books.post(
        "/api/billing-schedules",
        json={"job_id": job["id"], "total_amount": "40000", "milestones": over},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "The milestones add up to $40,000.01, more than the PO value of $40,000.00."
    )
    # nothing was kept
    assert books.get(f"/api/billing-schedules?job_id={job['id']}").json() == []
    # and an edit that would take a schedule past it is refused the same way
    s = _schedule(books, job["id"])
    r = books.put(f"/api/billing-schedules/{s['id']}", json={"total_amount": "39999"})
    assert r.status_code == 422 and "more than the PO value" in r.json()["detail"]
    assert books.get(f"/api/billing-schedules/{s['id']}").json() == s


@pytest.mark.parametrize(
    "milestone, words",
    [
        ({"description": "Both", "percent": 10, "amount": 5}, "give one of the two"),
        ({"description": "Neither"}, "give one of the two"),
        ({"description": "  ", "percent": 10}, "Give the milestone a description."),
        ({"description": "Zero", "amount": 0}, "amount is more than zero"),
        ({"description": "Negative", "amount": "-5"}, "amount is more than zero"),
        ({"description": "Past all", "percent": "100.5"}, "no more than 100"),
        ({"description": "Mills", "amount": "10.005"}, "is in whole cents"),
        ({"description": "Fine", "percent": "10.00001"}, "at most four decimals"),
    ],
)
def test_a_milestone_that_makes_no_sense_is_refused_in_a_sentence(
    books, seed_customer, milestone, words
):
    job = _job(books, seed_customer.id)
    r = books.post(
        "/api/billing-schedules",
        json={"job_id": job["id"], "total_amount": "1000", "milestones": [milestone]},
    )
    assert r.status_code == 422, r.text
    assert words in r.text


def test_the_po_value_is_more_than_zero_and_an_unknown_field_is_refused(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    r = books.post(
        "/api/billing-schedules", json={"job_id": job["id"], "total_amount": "0"}
    )
    assert r.status_code == 422 and "The PO value is more than zero." in r.text
    r = books.post(
        "/api/billing-schedules",
        json={"job_id": job["id"], "total_amount": "10", "lines": []},
    )
    assert r.status_code == 422
    r = books.post(
        "/api/billing-schedules", json={"job_id": 999999, "total_amount": "10"}
    )
    assert r.status_code == 404 and r.json()["detail"] == "Job not found"


def test_a_job_has_one_billing_schedule(books, seed_customer):
    job = _job(books, seed_customer.id)
    _schedule(books, job["id"])
    again = _schedule(books, job["id"], status=409)
    assert "already has a billing schedule" in again["detail"]
    # another job takes its own
    _schedule(books, _job(books, seed_customer.id, name="Second order")["id"])


# ── events, dates and status ──────────────────────────────────────────


def test_an_event_is_marked_complete_by_hand_and_can_be_taken_back(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    drawings = _by_no(s)[2]
    s = _complete(books, s, drawings, on="2026-02-10")
    assert _by_no(s)[2]["status"] == "ready"
    assert _by_no(s)[2]["completed_on"] == "2026-02-10"
    assert s["ready"] == 20000.0
    # sent again, it corrects the date
    s = _complete(books, s, drawings, on="2026-02-12")
    assert _by_no(s)[2]["completed_on"] == "2026-02-12"
    r = books.post(
        f"/api/billing-schedules/{s['id']}/milestones/{drawings['id']}/reopen", json={}
    )
    assert r.status_code == 200, r.text
    assert _by_no(r.json())[2]["status"] == "pending"
    assert _by_no(r.json())[2]["completed_on"] is None
    # nothing to take back twice
    r = books.post(
        f"/api/billing-schedules/{s['id']}/milestones/{drawings['id']}/reopen"
    )
    assert r.status_code == 409 and "is not marked complete" in r.json()["detail"]


def test_a_date_with_no_event_is_ready_when_it_arrives(books, seed_customer):
    job = _job(books, seed_customer.id)
    today = date.today()
    rows = [
        {"description": "Due today", "amount": "100", "due_date": today.isoformat()},
        {
            "description": "Due tomorrow",
            "amount": "100",
            "due_date": (today + timedelta(days=1)).isoformat(),
        },
        {"description": "No date, no event", "amount": "100"},
    ]
    s = _schedule(books, job["id"], rows, total_amount="300")
    assert [m["status"] for m in s["milestones"]] == ["ready", "pending", "pending"]
    # a milestone not due yet is invoiced sooner by marking it complete
    early = _invoice(books, s, _by_no(s)[2], status=409)
    assert "is not due until" in early["detail"]
    s = _complete(books, s, _by_no(s)[2])
    assert _by_no(s)[2]["status"] == "ready"


def test_a_milestone_of_another_schedule_is_not_found(books, seed_customer):
    a = _schedule(books, _job(books, seed_customer.id)["id"])
    b = _schedule(books, _job(books, seed_customer.id, name="Other")["id"])
    r = books.post(
        f"/api/billing-schedules/{a['id']}/milestones/{_by_no(b)[1]['id']}/complete"
    )
    assert r.status_code == 404 and r.json()["detail"] == "Milestone not found"
    assert books.get("/api/billing-schedules/999999").status_code == 404


# ── a milestone's invoice ──────────────────────────────────────────────


def test_one_ready_milestone_is_invoiced_alone_and_only_once(
    books, seed_customer, db_session
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    s = _complete(books, s, _by_no(s)[2])
    made = _invoice(books, s, _by_no(s)[2])
    inv = books.get(f"/api/invoices/{made['invoice_id']}").json()
    assert inv["invoice_number"] == made["invoice_number"]
    assert inv["customer_id"] == seed_customer.id
    assert inv["po_number"] == "PO-4410" and inv["date"] == "2026-02-11"
    assert inv["job_id"] == job["id"]
    assert float(inv["subtotal"]) == 10000.0 and made["total"] == float(inv["total"])
    assert len(inv["lines"]) == 1
    line = inv["lines"][0]
    assert line["description"] == "25% upon drawing approval"
    assert float(line["amount"]) == 10000.0 and line["job_id"] == job["id"]
    assert "milestone 2 of 3" in inv["notes"]
    rows = _by_no(made["schedule"])
    assert rows[2]["status"] == "invoiced"
    assert rows[2]["invoice_id"] == inv["id"]
    assert rows[2]["invoice_number"] == inv["invoice_number"]
    # the other milestones were not invoiced with it
    assert rows[1]["invoice_id"] is None and rows[3]["invoice_id"] is None
    assert made["schedule"]["invoiced"] == 10000.0
    assert made["schedule"]["unbilled"] == 30000.0
    assert made["schedule"]["unpaid"] == float(inv["balance_due"])
    # a second request is refused and makes no second invoice
    again = _invoice(books, s, _by_no(s)[2], status=409)
    assert again["detail"] == (
        f"Milestone 2 (25% upon drawing approval) is already on invoice "
        f"{inv['invoice_number']}. A milestone is invoiced once."
    )
    from app.models.invoices import Invoice

    assert db_session.query(Invoice).count() == 1


def test_a_milestone_waiting_on_its_event_is_not_invoiced(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    r = _invoice(books, s, _by_no(s)[3], status=409)
    assert r["detail"] == (
        "Milestone 3 (Balance upon delivery) waits on Delivery. Mark it "
        "complete before invoicing it."
    )
    after = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert after["invoiced"] == 0.0 and _by_no(after)[3]["invoice_id"] is None


def test_paid_unpaid_and_left_to_bill_follow_the_invoices(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    first = _invoice(books, s, _by_no(s)[1])
    s = _complete(books, s, _by_no(s)[2])
    second = _invoice(books, s, _by_no(s)[2])
    owed = books.get(f"/api/invoices/{first['invoice_id']}").json()["balance_due"]
    r = books.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-02-20",
            "amount": owed,
            "method": "Check",
            "allocations": [{"invoice_id": first["invoice_id"], "amount": owed}],
        },
    )
    assert r.status_code == 201, r.text
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    rows = _by_no(s)
    assert [rows[n]["status"] for n in (1, 2, 3)] == ["paid", "invoiced", "pending"]
    assert s["invoiced"] == 20000.0 and s["unbilled"] == 20000.0
    assert s["paid"] == float(owed) and s["unpaid"] == second["total"]
    assert rows[1]["invoice_balance_due"] == 0.0
    # the list's status filter: what can be invoiced now, and what is paid
    assert books.get("/api/billing-schedules?status=ready").json() == []
    assert [
        x["id"] for x in books.get("/api/billing-schedules?status=paid").json()
    ] == [s["id"]]
    r = books.get("/api/billing-schedules?status=late")
    assert r.status_code == 422 and "Ready to invoice" in r.text
    assert books.get("/api/billing-schedules?nope=1").status_code == 422


def test_voiding_the_invoice_makes_the_milestone_ready_again(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    made = _invoice(books, s, _by_no(s)[1])
    r = books.post(f"/api/invoices/{made['invoice_id']}/void")
    assert r.status_code == 200, r.text
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert _by_no(s)[1]["status"] == "ready" and _by_no(s)[1]["invoice_id"] is None
    assert s["invoiced"] == 0.0 and s["unbilled"] == 40000.0
    # and it is invoiced again, on a new invoice
    again = _invoice(books, s, _by_no(s)[1])
    assert again["invoice_id"] != made["invoice_id"]


def test_an_invoice_in_a_closed_period_is_refused_and_links_nothing(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    assert (
        books.put("/api/settings", json={"closing_date": "2026-03-31"}).status_code
        == 200
    )
    try:
        r = books.post(
            f"/api/billing-schedules/{s['id']}/milestones/{_by_no(s)[1]['id']}/invoice",
            json={"date": "2026-02-11"},
        )
        assert r.status_code in (400, 403, 409), r.text
        after = books.get(f"/api/billing-schedules/{s['id']}").json()
        assert _by_no(after)[1]["status"] == "ready"
        assert after["invoiced"] == 0.0
        # the schedule itself posts nothing, so it is still edited
        r = books.put(f"/api/billing-schedules/{s['id']}", json={"notes": "Rev B"})
        assert r.status_code == 200, r.text
    finally:
        books.put("/api/settings", json={"closing_date": ""})


# ── editing without touching what was invoiced ────────────────────────


def test_an_invoiced_milestone_is_kept_as_billed_and_the_rest_are_edited(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    made = _invoice(books, s, _by_no(s)[1])
    rows = _by_no(made["schedule"])
    keep = {"id": rows[1]["id"], "description": rows[1]["description"], "percent": 25}

    def put(milestones, **extra):
        return books.put(
            f"/api/billing-schedules/{s['id']}",
            json={"milestones": milestones, **extra},
        )

    # its amount or its words cannot change, and it cannot be removed
    r = put([{**keep, "percent": 30}])
    assert r.status_code == 409
    assert r.json()["detail"] == (
        f"Milestone 1 (25% upon order) is on invoice {made['invoice_number']} "
        "and cannot be changed. Void the invoice first."
    )
    r = put([{**keep, "description": "Deposit"}])
    assert r.status_code == 409 and "cannot be changed" in r.json()["detail"]
    r = put([{"description": "All of it", "percent": 100}])
    assert r.status_code == 409 and "cannot be removed" in r.json()["detail"]
    # the others are edited, added and removed around it; the PO value goes up
    r = put(
        [
            keep,
            {"description": "FAT", "amount": "15000", "event": "Factory test"},
            {"id": rows[3]["id"], "description": "Delivery", "percent": 50},
        ],
        total_amount="50000",
    )
    assert r.status_code == 200, r.text
    after = _by_no(r.json())
    # the invoiced milestone keeps what was billed; the percent one follows
    assert after[1]["amount"] == 10000.0 and after[1]["status"] == "invoiced"
    assert after[2]["description"] == "FAT" and after[2]["amount"] == 15000.0
    assert after[3]["id"] == rows[3]["id"] and after[3]["amount"] == 25000.0
    assert len(after) == 3 and r.json()["unscheduled"] == 0.0
    inv = books.get(f"/api/invoices/{made['invoice_id']}").json()
    assert float(inv["subtotal"]) == 10000.0
    # a milestone that is not this schedule's is refused
    r = put([keep, {"id": 999999, "description": "Stray", "amount": 1}])
    assert r.status_code == 404
    r = put([keep, keep])
    assert r.status_code == 422 and "sent twice" in r.json()["detail"]


def test_a_new_po_value_moves_percent_milestones_not_yet_invoiced(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"], [ORDER, DRAWINGS], total_amount="1000")
    _invoice(books, s, _by_no(s)[1])
    r = books.put(f"/api/billing-schedules/{s['id']}", json={"total_amount": "2000"})
    assert r.status_code == 200, r.text
    rows = _by_no(r.json())
    assert rows[1]["amount"] == 250.0  # billed: kept
    assert rows[2]["amount"] == 500.0  # 25% of the new value
    # what the edit left out is unchanged
    assert r.json()["po_number"] == "PO-4410"
    # a completion recorded earlier survives an edit of the list
    s = _complete(books, r.json(), rows[2])
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "milestones": [
                {
                    "id": rows[1]["id"],
                    "description": ORDER["description"],
                    "percent": 25,
                },
                {"id": rows[2]["id"], "description": "Drawings", "percent": 25},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert _by_no(r.json())[2]["completed_on"] == "2026-02-10"


def test_delete_is_refused_while_a_milestone_is_on_an_invoice(
    books, seed_customer, db_session
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    made = _invoice(books, s, _by_no(s)[1])
    r = books.delete(f"/api/billing-schedules/{s['id']}")
    assert r.status_code == 409
    assert made["invoice_number"] in r.json()["detail"]
    assert books.post(f"/api/invoices/{made['invoice_id']}/void").status_code == 200
    r = books.delete(f"/api/billing-schedules/{s['id']}")
    assert r.status_code == 200 and r.json() == {"deleted": True}
    assert db_session.query(BillingSchedule).count() == 0
    assert db_session.query(BillingMilestone).count() == 0


def test_a_job_with_a_billing_schedule_is_not_deleted(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    r = books.delete(f"/api/jobs/{job['id']}")
    assert r.status_code == 409
    assert "1 billing schedule" in r.json()["detail"]
    assert books.delete(f"/api/billing-schedules/{s['id']}").status_code == 200
    assert books.delete(f"/api/jobs/{job['id']}").status_code == 200


# ── one billing tool per job ─────────────────────────────────────────


SOV_LINE = {"description": "Sitework", "scheduled_value": "5000"}


def test_a_job_on_a_billing_schedule_takes_no_sov_and_no_pay_application(
    books, seed_customer
):
    assert (
        books.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    job = _job(books, seed_customer.id)
    _schedule(books, job["id"])
    r = books.put(f"/api/jobs/{job['id']}/sov", json={"lines": [SOV_LINE]})
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "This job is billed by its billing schedule. A job uses one billing "
        "tool, so it has no schedule of values and no pay applications. "
        "Delete the billing schedule to bill the job that way."
    )
    assert books.get(f"/api/jobs/{job['id']}/contract").json()["sov"] == []
    r = books.post("/api/pay-applications", json={"job_id": job["id"]})
    assert r.status_code == 409
    assert "billed by its billing schedule" in r.json()["detail"]
    r = books.post(f"/api/jobs/{job['id']}/contract/from-estimate/999999")
    assert r.status_code == 409
    assert "billed by its billing schedule" in r.json()["detail"]


def test_a_job_on_a_schedule_of_values_takes_no_billing_schedule(books, seed_customer):
    assert (
        books.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    job = _job(books, seed_customer.id)
    r = books.put(f"/api/jobs/{job['id']}/sov", json={"lines": [SOV_LINE]})
    assert r.status_code == 200, r.text
    refused = _schedule(books, job["id"], status=409)
    assert refused["detail"] == (
        "This job is billed by its schedule of values on pay applications. A "
        "job uses one billing tool, so it cannot have a billing schedule as "
        "well."
    )
    # with the schedule of values emptied again, the job is free to choose
    r = books.put(f"/api/jobs/{job['id']}/sov", json={"lines": []})
    assert r.status_code == 200, r.text
    _schedule(books, job["id"])


def _sov(client, job_id):
    return client.get(f"/api/jobs/{job_id}/contract").json()["sov"]


def test_a_contingency_writes_no_sov_line_on_a_billing_schedule_job(
    books, seed_customer
):
    """The contingency term writes its own schedule of values line. On a job
    with a billing schedule it is saved as a term only, and its line comes
    with the schedule of values when the billing schedule is deleted; a job
    whose only line is that one is still free to take a billing schedule."""
    assert (
        books.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    terms = {
        "contract_type": "lump_sum",
        "contract_amount": 10000,
        "contingency_amount": 500,
    }
    r = books.put(f"/api/jobs/{job['id']}/contract", json=terms)
    assert r.status_code == 200, r.text
    assert float(r.json()["contract"]["contingency_amount"]) == 500.0
    assert _sov(books, job["id"]) == []
    # deleted: the schedule of values gets the contingency's line
    assert books.delete(f"/api/billing-schedules/{s['id']}").status_code == 200
    lines = _sov(books, job["id"])
    assert [(ln["kind"], float(ln["scheduled_value"])) for ln in lines] == [
        ("contingency", 500.0)
    ]
    # and that line, which nobody typed, does not lock the job out
    _schedule(books, job["id"])
    assert _sov(books, job["id"]) == []


def test_an_approved_change_order_writes_no_sov_line_on_a_billing_schedule_job(
    books, seed_customer
):
    assert (
        books.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    job = _job(books, seed_customer.id)
    r = books.put(
        f"/api/jobs/{job['id']}/contract",
        json={"contract_type": "lump_sum", "contract_amount": 10000},
    )
    assert r.status_code == 200, r.text
    s = _schedule(books, job["id"])
    line = {
        "description": "Added bracing",
        "cost_type": "material",
        "quantity": 1,
        "unit_cost": 1000,
        "markup_pct": 10,
    }

    def change_order():
        r = books.post(
            "/api/change-orders",
            json={
                "job_id": job["id"],
                "kind": "owner",
                "funding": "contract",
                "lines": [line],
            },
        )
        assert r.status_code == 201, r.text
        co = r.json()
        assert books.post(f"/api/change-orders/{co['id']}/submit").status_code == 200
        r = books.post(f"/api/change-orders/{co['id']}/approve")
        assert r.status_code == 200, r.text
        return co

    kept, undone = change_order(), change_order()
    contract = books.get(f"/api/jobs/{job['id']}/contract").json()
    # the contract moved by both; the schedule of values got no line
    assert float(contract["contract"]["contract_amount"]) == 12200.0
    assert contract["sov"] == []
    # one is voided with no line to remove
    r = books.post(f"/api/change-orders/{undone['id']}/void")
    assert r.status_code == 200, r.text
    # deleted: the change order still approved gets its line, once
    assert books.delete(f"/api/billing-schedules/{s['id']}").status_code == 200
    lines = _sov(books, job["id"])
    assert [(ln["kind"], float(ln["scheduled_value"])) for ln in lines] == [
        ("change_order", 1100.0)
    ]
    assert lines[0]["description"].startswith(kept["number"])
    # a line a change order wrote does not lock the job out either
    _schedule(books, job["id"])
    assert _sov(books, job["id"]) == []


# ── what was billed stays billed ──────────────────────────────────────


QUARTER = {"description": "25% upon order", "percent": 25, "due_date": "2026-01-05"}


def _quarter_invoiced(books, customer_id):
    job = _job(books, customer_id)
    s = _schedule(books, job["id"], milestones=[QUARTER], total_amount="10000.00")
    made = _invoice(books, s, _by_no(s)[1])
    return job, s, books.get(f"/api/invoices/{made['invoice_id']}").json()


def test_a_milestones_invoice_keeps_its_lines_customer_and_job(books, seed_customer):
    job, s, inv = _quarter_invoiced(books, seed_customer.id)
    refusal = (
        "This invoice bills Milestone 1 (25% upon order) of the job's billing "
        "schedule, so its lines, customer and job stay as billed. To change "
        "them, void the invoice, change the milestone on the billing schedule "
        "and invoice it again. The dates, terms and notes can be edited here."
    )
    other = books.post("/api/customers", json={"name": "Second buyer"})
    assert other.status_code == 201, other.text
    for body in (
        {"lines": [{"description": "25% upon order", "rate": "50000.00"}]},
        {"job_id": None},
        {"customer_id": other.json()["id"]},
    ):
        r = books.put(f"/api/invoices/{inv['id']}", json=body)
        assert r.status_code == 409, (body, r.text)
        assert r.json()["detail"] == refusal
    # the invoice form sends every line as stored with what was edited
    as_stored = [
        {
            "item_id": ln["item_id"],
            "description": ln["description"],
            "quantity": ln["quantity"],
            "rate": ln["rate"],
            "job_id": ln["job_id"],
        }
        for ln in inv["lines"]
    ]
    r = books.put(
        f"/api/invoices/{inv['id']}",
        json={
            "customer_id": inv["customer_id"],
            "job_id": job["id"],
            "notes": "Sent to the buyer's payables desk",
            "date": "2026-02-12",
            "terms": "Net 15",
            "lines": as_stored,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["notes"] == "Sent to the buyer's payables desk"
    assert float(r.json()["subtotal"]) == 2500.0
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert s["invoiced"] == 2500.0 and s["unbilled"] == 7500.0
    assert _by_no(s)[1]["invoice_total"] == s["unpaid"] == float(r.json()["total"])
    assert _by_no(s)[1]["invoice_date"] == "2026-02-12"


def test_a_voided_percent_milestone_comes_back_at_todays_po_value(books, seed_customer):
    _, s, inv = _quarter_invoiced(books, seed_customer.id)
    r = books.put(
        f"/api/billing-schedules/{s['id']}", json={"total_amount": "20000.00"}
    )
    assert r.status_code == 200, r.text
    assert _by_no(r.json())[1]["amount"] == 2500.0  # what was billed
    assert books.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    row = _by_no(s)[1]
    assert (row["status"], row["percent"], row["amount"]) == ("ready", 25.0, 5000.0)
    again = _invoice(books, s, row)
    assert again["total"] == 5000.0


def test_a_void_never_lets_the_schedule_bill_past_the_po_value(books, seed_customer):
    """While a percent milestone is on an invoice the PO value is raised and
    the room is given to another milestone. Voided, the first is its larger
    share again, and the two no longer fit: the one that would bill past the
    PO value is refused."""
    _, s, inv = _quarter_invoiced(books, seed_customer.id)
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "total_amount": "20000.00",
            "milestones": [
                {"id": _by_no(s)[1]["id"], **QUARTER},
                {
                    "description": "Balance",
                    "amount": "17500.00",
                    "due_date": "2026-01-06",
                },
            ],
        },
    )
    assert r.status_code == 200, r.text
    assert books.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert s["scheduled"] == 22500.0
    _invoice(books, s, _by_no(s)[2])
    refused = _invoice(books, s, _by_no(s)[1], status=409)
    assert refused["detail"] == (
        "Invoicing Milestone 1 (25% upon order) for $5,000.00 would take this "
        "schedule to $22,500.00 invoiced, more than the PO value of "
        "$20,000.00. Change the milestones or the PO value first."
    )


def _split(*percents):
    return [
        {"description": f"Part {n}", "percent": p} for n, p in enumerate(percents, 1)
    ]


@pytest.mark.parametrize(
    "total, percents, amounts, unscheduled",
    [
        # each half rounds up to 500.01: the last one takes the odd cent
        ("1000.01", ("50", "50"), [500.01, 500.0], 0.0),
        ("100.02", ("25", "25", "25", "25"), [25.01, 25.01, 25.01, 24.99], 0.0),
        # the rounding can leave a cent over as well
        ("100.00", ("33.3333", "33.3333", "33.3334"), [33.33, 33.33, 33.34], 0.0),
        # not 100%: nothing is settled, and the cent stays off the milestones
        ("1000.00", ("33.3333", "33.3333", "33.3333"), [333.33, 333.33, 333.33], 0.01),
    ],
)
def test_percents_that_add_up_to_100_add_up_to_the_po_value(
    books, seed_customer, total, percents, amounts, unscheduled
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"], milestones=_split(*percents), total_amount=total)
    assert [m["amount"] for m in s["milestones"]] == amounts
    assert s["scheduled"] == float(total) - unscheduled
    assert s["unscheduled"] == unscheduled


def test_a_full_percent_split_follows_a_new_po_value_and_an_invoice(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(
        books,
        job["id"],
        milestones=[
            {"description": "Half upon order", "percent": 50, "due_date": "2026-01-05"},
            {
                "description": "Half upon delivery",
                "percent": 50,
                "due_date": "2026-01-06",
            },
        ],
        total_amount="1000.01",
    )
    r = books.put(f"/api/billing-schedules/{s['id']}", json={"total_amount": "1000.03"})
    assert [m["amount"] for m in r.json()["milestones"]] == [500.02, 500.01]
    # the last one is on an invoice: the other takes the odd cent
    _invoice(books, s, _by_no(s)[2])
    r = books.put(f"/api/billing-schedules/{s['id']}", json={"total_amount": "1000.01"})
    assert r.status_code == 200, r.text
    assert [m["amount"] for m in r.json()["milestones"]] == [500.0, 500.01]


def test_two_requests_for_one_milestone_leave_it_on_one_invoice(
    books, seed_customer, db_session, monkeypatch
):
    """The invoice path commits before the milestone is linked. A second
    request that billed the milestone in that gap keeps it: this one voids
    the invoice it made and says so."""
    from app.models.invoices import Invoice, InvoiceStatus
    from app.routes.invoices import crud

    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    row = _by_no(s)[1]
    real = crud.post_invoice
    theirs = {}

    def racing(data, db, **kw):
        mine = real(data, db, **kw)
        if not theirs:
            other = real(data, db, **kw)
            theirs.update(id=other.id, number=other.invoice_number)
            db.query(BillingMilestone).filter(BillingMilestone.id == row["id"]).update(
                {"invoice_id": other.id}
            )
            db.commit()
        return mine

    monkeypatch.setattr(crud, "post_invoice", racing)
    refused = _invoice(books, s, row, status=409)
    assert refused["detail"].startswith(
        "Milestone 1 (25% upon order) was invoiced by someone else just now, "
        f"on invoice {theirs['number']}. Invoice "
    )
    assert refused["detail"].endswith(
        ", made here for it, was voided. A milestone is invoiced once."
    )
    db_session.expire_all()
    live = db_session.query(Invoice).filter(Invoice.status != InvoiceStatus.VOID).all()
    assert [i.id for i in live] == [theirs["id"]]
    assert db_session.query(Invoice).count() == 2
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert _by_no(s)[1]["invoice_id"] == theirs["id"]
    assert s["invoiced"] == 10000.0


def test_a_milestone_is_not_marked_complete_on_a_day_yet_to_come(books, seed_customer):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    ahead = (date.today() + timedelta(days=1)).isoformat()
    refused = _complete(books, s, _by_no(s)[2], on=ahead, status=422)
    assert refused["detail"] == (
        f"Milestone 2 (25% upon drawing approval) cannot be marked complete on "
        f"{ahead}: that day has not come yet. Give the day it was reached, "
        "today or earlier."
    )
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert _by_no(s)[2]["status"] == "pending"
    _invoice(books, s, _by_no(s)[2], status=409)
    s = _complete(books, s, _by_no(s)[2], on=date.today().isoformat())
    assert _by_no(s)[2]["status"] == "ready"


# ── roles, the audit log and Activity ─────────────────────────────────


def test_a_read_only_sign_in_reads_and_never_writes(books, seed_customer, db_session):
    from app.models.users import User
    from app.services import auth as auth_service

    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    db_session.add(
        User(
            username="readonly-1090",
            display_name="Read only",
            password_hash=auth_service.hash_password(_PW0),
            role="readonly",
            is_active=True,
        )
    )
    db_session.commit()
    books.post("/api/auth/logout")
    _sign_in(books, "readonly-1090", _PW0)
    assert books.get(f"/api/billing-schedules?job_id={job['id']}").json() == [s]
    assert books.get(f"/api/billing-schedules/{s['id']}").status_code == 200
    one = _by_no(s)[1]["id"]
    base = f"/api/billing-schedules/{s['id']}"
    writes = [
        books.post(
            "/api/billing-schedules", json={"job_id": job["id"], "total_amount": 5}
        ),
        books.put(base, json={"notes": "x"}),
        books.delete(base),
        books.post(f"{base}/milestones/{one}/complete", json={}),
        books.post(f"{base}/milestones/{one}/reopen", json={}),
        books.post(f"{base}/milestones/{one}/invoice", json={}),
    ]
    assert [w.status_code for w in writes] == [403] * 6
    db_session.expire_all()
    assert db_session.get(BillingSchedule, s["id"]).notes is None
    assert db_session.get(BillingMilestone, one).invoice_id is None


def test_every_write_is_in_the_audit_log_and_activity_tells_it(
    books, seed_customer, db_session
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    s = _complete(books, s, _by_no(s)[2])
    made = _invoice(books, s, _by_no(s)[2])
    r = books.put(f"/api/billing-schedules/{s['id']}", json={"po_number": "PO-4410-A"})
    assert r.status_code == 200, r.text

    def rows(table, action):
        return (
            db_session.query(AuditLog)
            .filter(AuditLog.table_name == table, AuditLog.action == action)
            .all()
        )

    assert len(rows("billing_schedules", "INSERT")) == 1
    assert len(rows("billing_milestones", "INSERT")) == 3
    header = rows("billing_schedules", "UPDATE")
    assert any("po_number" in (h.changed_fields or []) for h in header)
    changed = [
        set(m.changed_fields or []) for m in rows("billing_milestones", "UPDATE")
    ]
    assert {"completed_on"} in changed  # the event marked complete
    assert {"invoice_id"} in changed  # the milestone tied to its invoice
    assert all(row.username for row in db_session.query(AuditLog).all())
    activity = books.get(f"/api/activity?type=billing_schedule&id={s['id']}")
    assert activity.status_code == 200, activity.text
    events = activity.json()["events"]
    assert events and "Billing Schedule PO-4410" in events[-1]["text"]
    assert any("25% upon order, $10,000.00" in d for d in events[-1]["details"])
    # the invoice has its own history, as any invoice
    inv = books.get(f"/api/activity?type=invoice&id={made['invoice_id']}")
    assert inv.status_code == 200 and inv.json()["events"]


# ── a milestone's Taxable box ───────────────────────────────────────


def _taxed_books(books):
    r = books.put("/api/settings", json={"default_tax_rate": "8"})
    assert r.status_code == 200, r.text


def test_a_milestone_is_not_taxable_unless_its_box_is_ticked(books, seed_customer):
    _taxed_books(books)
    job = _job(books, seed_customer.id)
    s = _schedule(
        books,
        job["id"],
        milestones=[
            QUARTER,
            {**QUARTER, "description": "Taxed part", "is_taxable": True},
        ],
        total_amount="10000.00",
    )
    rows = _by_no(s)
    assert rows[1]["is_taxable"] is False and rows[2]["is_taxable"] is True
    plain = _invoice(books, s, rows[1])
    inv = books.get(f"/api/invoices/{plain['invoice_id']}").json()
    # the default is off: a taxed customer pays the PO value, no tax on top
    assert inv["lines"][0]["is_taxable"] is False
    assert float(inv["tax_amount"]) == 0 and float(inv["total"]) == 2500.0
    taxed = _invoice(books, s, rows[2])
    inv = books.get(f"/api/invoices/{taxed['invoice_id']}").json()
    assert inv["lines"][0]["is_taxable"] is True
    assert float(inv["subtotal"]) == 2500.0
    assert float(inv["tax_amount"]) == 200.0 and float(inv["total"]) == 2700.0
    # the schedule's figures are milestone amounts before tax
    s = taxed["schedule"]
    assert s["invoiced"] == 5000.0 and s["unbilled"] == 5000.0
    assert s["unpaid"] == 2500.0 + 2700.0


_EXEMPT_JOB = {
    "is_taxable": False,
    "exempt_certificate_number": "EX-4410",
    "exempt_certificate_state": "IL",
    "exempt_certificate_kind": "public_entity",
}


@pytest.mark.parametrize("exempt", ["customer", "job"])
def test_a_ticked_milestone_adds_no_tax_for_an_exempt_customer_or_job(
    books, seed_customer, exempt
):
    _taxed_books(books)
    if exempt == "customer":
        r = books.post(
            "/api/customers", json={"name": "Exempt Buyer", "is_taxable": False}
        )
        assert r.status_code == 201, r.text
        job = _job(books, r.json()["id"])
    else:
        job = _job(books, seed_customer.id, **_EXEMPT_JOB)
    s = _schedule(
        books,
        job["id"],
        milestones=[{**QUARTER, "is_taxable": True}],
        total_amount="10000.00",
    )
    made = _invoice(books, s, _by_no(s)[1])
    inv = books.get(f"/api/invoices/{made['invoice_id']}").json()
    # the box stays ticked on the schedule; the exempt sale is charged no tax
    assert made["schedule"]["milestones"][0]["is_taxable"] is True
    assert inv["lines"][0]["is_taxable"] is False
    assert float(inv["tax_amount"]) == 0 and float(inv["total"]) == 2500.0
    # the form sends the lines as stored: that is no change to the invoice
    line = {
        k: inv["lines"][0][k]
        for k in ("item_id", "description", "quantity", "rate", "job_id")
    }
    for body in ({**line, "is_taxable": False}, line):
        r = books.put(
            f"/api/invoices/{inv['id']}", json={"lines": [body], "notes": "Thanks"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["lines"][0]["is_taxable"] is False
        assert float(r.json()["tax_amount"]) == 0


def test_the_box_is_kept_when_left_out_and_locked_once_invoiced(books, seed_customer):
    _taxed_books(books)
    job = _job(books, seed_customer.id)
    s = _schedule(
        books,
        job["id"],
        milestones=[{**QUARTER, "is_taxable": True}, {**QUARTER, "description": "B"}],
        total_amount="10000.00",
    )
    rows = _by_no(s)
    # an edit that leaves the box out keeps it; a new milestone starts off
    sent = [
        {
            k: v
            for k, v in r.items()
            if k in ("id", "description", "percent", "due_date")
        }
        for r in s["milestones"]
    ]
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={"milestones": sent + [{"description": "C", "amount": "100.00"}]},
    )
    assert r.status_code == 200, r.text
    assert [m["is_taxable"] for m in r.json()["milestones"]] == [True, False, False]
    made = _invoice(books, s, rows[1])
    # on an invoice, the box stays as billed
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={"milestones": [{**sent[0], "is_taxable": False}, sent[1]]},
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        f"Milestone 1 (25% upon order) is on invoice {made['invoice_number']} "
        "and cannot be changed. Void the invoice first."
    )
    # and the invoice line follows the milestone: its tax box is locked
    inv = books.get(f"/api/invoices/{made['invoice_id']}").json()
    line = {
        k: inv["lines"][0][k]
        for k in ("item_id", "description", "quantity", "rate", "job_id")
    }
    r = books.put(
        f"/api/invoices/{inv['id']}", json={"lines": [{**line, "is_taxable": False}]}
    )
    assert r.status_code == 409, r.text
    assert "stay as billed" in r.json()["detail"]
    # sent as stored, or without its tax box, the line is no change
    for body in ({**line, "is_taxable": True}, line):
        r = books.put(f"/api/invoices/{inv['id']}", json={"lines": [body]})
        assert r.status_code == 200, r.text
        assert r.json()["lines"][0]["is_taxable"] is True
        assert float(r.json()["tax_amount"]) == 200.0


def _age(db):
    """Move the audit rows written so far back a minute, so the next save
    is its own event (SQLite stamps to the second)."""
    for row in db.query(AuditLog).all():
        if row.timestamp is not None:
            row.timestamp = row.timestamp - timedelta(minutes=1)
    db.commit()


def test_activity_calls_a_billing_schedules_line_a_milestone(
    books, seed_customer, db_session
):
    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"], milestones=[QUARTER], total_amount="10000.00")
    one = s["milestones"][0]
    _age(db_session)
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "milestones": [
                {"id": one["id"], "description": "25% upon order", "percent": "30"},
                {"description": "Balance", "amount": "1000.00"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    two = r.json()["milestones"][1]
    _age(db_session)
    r = books.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "milestones": [
                {"id": two["id"], "description": "Balance", "amount": "1000.00"}
            ]
        },
    )
    assert r.status_code == 200, r.text
    events = books.get(f"/api/activity?type=billing_schedule&id={s['id']}").json()[
        "events"
    ]
    details = [d for e in events for d in e["details"]]
    assert any(d.startswith("Milestone: 25% upon order") for d in details)
    assert any(d.startswith("Milestone 25% upon order") for d in details)
    assert any(d.startswith("Milestone added: Balance") for d in details)
    assert any(d.startswith("Milestone removed: 25% upon order") for d in details)
    assert not any(d.startswith("Line") for d in details)
    # the milestone removed is a DELETE in the audit log, with what it was
    gone = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "billing_milestones",
            AuditLog.action == "DELETE",
            AuditLog.record_id == one["id"],
        )
        .one()
    )
    assert gone.old_values["description"] == "25% upon order"


# ── the migration ───────────────────────────────────────────────────


def test_the_migration_adds_and_drops_the_two_tables(tmp_path):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    db = tmp_path / "billing.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("c1090b5d7f9a").down_revision == "c1231a7b9d2e"
    command.upgrade(cfg, "c1231a7b9d2e")

    def tables():
        with sqlite3.connect(db) as conn:
            return {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }

    assert not {"billing_schedules", "billing_milestones"} & tables()
    command.upgrade(cfg, "c1090b5d7f9a")  # its own step (#770)
    assert {"billing_schedules", "billing_milestones"} <= tables()
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(billing_milestones)")}
        assert {"percent", "amount", "event", "due_date", "completed_on"} <= cols
        assert "invoice_id" in cols and "is_taxable" in cols
        # one schedule per job
        conn.execute("INSERT INTO customers (id, name, is_active) VALUES (1, 'A', 1)")
        conn.execute(
            "INSERT INTO jobs (id, customer_id, name, status, is_active, is_taxable)"
            " VALUES (1, 1, 'J', 'in_progress', 1, 1)"
        )
        conn.execute(
            "INSERT INTO billing_schedules (job_id, total_amount) VALUES (1, 10)"
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO billing_schedules (job_id, total_amount) VALUES (1, 20)"
            )
    command.upgrade(cfg, "c1090b5d7f9a")  # again: a no-op
    command.downgrade(cfg, "c1231a7b9d2e")
    assert not {"billing_schedules", "billing_milestones"} & tables()


def test_the_migration_gives_an_earlier_milestones_table_its_taxable_column(
    tmp_path,
):
    from alembic import command
    from alembic.config import Config

    db = tmp_path / "earlier.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    command.upgrade(cfg, "c1231a7b9d2e")
    with sqlite3.connect(db) as conn:
        # the tables as this migration first made them, before the column
        conn.execute(
            "CREATE TABLE billing_schedules (id INTEGER PRIMARY KEY, "
            "job_id INTEGER NOT NULL, total_amount NUMERIC NOT NULL DEFAULT 0)"
        )
        conn.execute(
            "CREATE TABLE billing_milestones (id INTEGER PRIMARY KEY, "
            "billing_schedule_id INTEGER NOT NULL, description VARCHAR(200))"
        )
        conn.execute(
            "INSERT INTO billing_milestones (billing_schedule_id, description) "
            "VALUES (1, 'A')"
        )
    command.upgrade(cfg, "c1090b5d7f9a")
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(billing_milestones)")}
        assert "is_taxable" in cols
        # a milestone already there is not taxable
        assert conn.execute("SELECT is_taxable FROM billing_milestones").fetchall() == [
            (0,)
        ]


# ── the job tab and the docs ─────────────────────────────────────────


def _node(script: str) -> str:
    out = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout


@requires_node
@pytest.mark.parametrize("construction", [False, True])
def test_the_billing_schedule_tab_is_on_every_company_type(construction):
    script = f"""
const fs = require('fs'), vm = require('vm');
const ctx = {{ console, window: {{}}, Terms: {{ isConstruction: () => {json.dumps(construction)} }} }};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/jobs.js', 'utf8') + '\\nthis.J = JobsPage;', ctx);
console.log(JSON.stringify(ctx.J.tabLabels()));
"""
    labels = json.loads(_node(script))
    assert labels["billing"] == "Billing schedule"
    if not construction:
        assert list(labels) == [
            "overview",
            "costs",
            "budget",
            "billing",
            "transactions",
            "time",
        ]


def test_the_script_is_loaded_and_its_writes_are_hidden_from_read_only():
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/billing_schedule.js"></script>' in index
    jobs = (JS / "jobs.js").read_text(encoding="utf-8")
    assert (
        "case 'billing': return await BillingSchedulePage.html(JobsPage._job);" in jobs
    )
    app = (JS / "app.js").read_text(encoding="utf-8")
    block = app[app.index("WRITE_ACTIONS:") : app.index("hideWriteControls(root)")]
    src = (JS / "billing_schedule.js").read_text(encoding="utf-8")
    called = set(re.findall(r'onclick="(BillingSchedulePage\.\w+)\(', src))
    # opening a change order is a read
    reads = {"BillingSchedulePage.refresh", "BillingSchedulePage.openChangeOrder"}
    # every button that writes is named for the read-only pass, or sits
    # inside the form a read-only sign-in is never shown
    in_form = {"BillingSchedulePage.addRow", "BillingSchedulePage.recalc"}
    for name in called - reads - in_form:
        assert f"'{name}'" in block, name
    assert '<form id="bs-form" data-write' in src
    # our own words, on the tab and in its dialogs
    assert "Billing schedule" in src and "milestone" in src
    # a taxable milestone's question allows for an exempt customer or job
    assert "m.is_taxable ? ' plus any sales tax' : ''" in src


@requires_node
def test_the_form_computes_a_row_as_the_server_does():
    script = """
const fs = require('fs'), vm = require('vm');
const ctx = { console, window: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/billing_schedule.js', 'utf8') + '\\nthis.B = BillingSchedulePage;', ctx);
const B = ctx.B;
console.log(JSON.stringify([
  B.lineCents(4000000, '25', ''), B.lineCents(10001, '33.3333', ''),
  B.lineCents(10001, '', '20.10'), B.lineCents(10001, '', ''), B.lineCents(100, '0.5', ''),
]));
"""
    assert json.loads(_node(script)) == [1000000, 3334, 2010, 0, 1]


@requires_node
def test_the_form_settles_a_full_percent_split_as_the_server_does():
    script = """
const fs = require('fs'), vm = require('vm');
const ctx = { console, window: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/billing_schedule.js', 'utf8') + '\\nthis.B = BillingSchedulePage;', ctx);
const B = ctx.B;
const p = (percent, more) => ({ percent, amount: '', ...more });
console.log(JSON.stringify([
  B.splitCents(100001, [p('50'), p('50')]),
  B.splitCents(10002, [p('25'), p('25'), p('25'), p('25')]),
  B.splitCents(10000, [p('33.3333'), p('33.3333'), p('33.3334')]),
  B.splitCents(100000, [p('33.3333'), p('33.3333'), p('33.3333')]),
  B.splitCents(100001, [p('50'), p('50', { locked: true, cents: '50002' })]),
  B.splitCents(100001, [p('50'), { percent: '', amount: '10.00' }]),
]));
"""
    assert json.loads(_node(script)) == [
        [50001, 50000],
        [2501, 2501, 2501, 2499],
        [3333, 3333, 3334],
        [33333, 33333, 33333],
        [50000, 50002],
        [50001, 1000],
    ]


def test_the_docs_state_the_api_tally_and_the_feature():
    from app.main import app

    spec = app.openapi()
    methods = {"get", "post", "put", "delete", "patch"}
    ops = sum(1 for item in spec["paths"].values() for m in item if m in methods)
    mine = [p for p in spec["paths"] if p.startswith("/api/billing-schedules")]
    assert len(mine) == 5
    assert sum(1 for p in mine for m in spec["paths"][p] if m in methods) == 8
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    features = (ROOT / "docs" / "features.md").read_text(encoding="utf-8")
    assert f"REST API ({ops} operations)" in readme
    assert f"{ops} operations on {len(spec['paths'])} paths" in features
    assert "| `/api/billing-schedules` |" in features
    assert "**Billing schedule**" in features
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = changelog[
        changelog.index("### v2.33.0") : changelog.index("\n### v2.32.4")
    ]
    # wherever the paragraph sits among the release's entries
    ours = [
        p for p in section.strip().split("\n\n") if p.startswith("**A billing schedule")
    ]
    assert len(ours) == 1
    assert "(#1090)" in ours[0]


# ── approved change orders: listed, outside the figures (B2) ─────────


BRACING = {
    "description": "Added bracing",
    "cost_type": "material",
    "quantity": 1,
    "unit_cost": 1000,
    "markup_pct": 10,
}


def _contract_job(books, customer_id, name="Switchgear order"):
    assert (
        books.put("/api/settings", json={"company_type": "construction"}).status_code
        == 200
    )
    job = _job(books, customer_id, name=name)
    r = books.put(
        f"/api/jobs/{job['id']}/contract",
        json={"contract_type": "lump_sum", "contract_amount": 10000},
    )
    assert r.status_code == 200, r.text
    return job


def _approved_co(books, job_id, funding="contract", on="2026-03-01", **extra):
    r = books.post(
        "/api/change-orders",
        json={
            "job_id": job_id,
            "kind": "owner",
            "funding": funding,
            "title": "Bracing",
            "description": "Brace the north bay",
            "lines": [BRACING],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    co = r.json()
    assert books.post(f"/api/change-orders/{co['id']}/submit").status_code == 200
    r = books.post(f"/api/change-orders/{co['id']}/approve", json={"approved_on": on})
    assert r.status_code == 200, r.text
    return co


FIGURES = ("total_amount", "scheduled", "invoiced", "unbilled", "ready", "paid")


def test_an_approved_change_order_is_listed_and_outside_the_figures(
    books, seed_customer
):
    job = _contract_job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    made = _invoice(books, s, _by_no(s)[1])
    before = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert before["change_orders"] == []
    co = _approved_co(books, job["id"])
    after = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert after["change_orders"] == [
        {
            "id": co["id"],
            "number": co["number"],
            "title": "Bracing",
            "description": "Brace the north bay",
            "approved_on": "2026-03-01",
            "amount": 1100.0,
        }
    ]
    # none of the schedule's figures moved, paid and unpaid included
    for key in FIGURES + ("unpaid",):
        assert after[key] == before[key], key
    # the contract and the job's own figures move as on any job, and the
    # schedule of values gets no line
    contract = books.get(f"/api/jobs/{job['id']}/contract").json()
    assert float(contract["contract"]["contract_amount"]) == 11100.0
    assert contract["sov"] == []
    # the milestone's invoice is untouched
    inv = books.get(f"/api/invoices/{made['invoice_id']}").json()
    assert float(inv["total"]) == made["total"]
    # voided, it leaves the list
    assert books.post(f"/api/change-orders/{co['id']}/void").status_code == 200
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert s["change_orders"] == []


def test_a_contingency_draw_is_not_listed(books, seed_customer):
    """A draw on the contingency moves no contract amount and is billed
    nowhere of its own, so it is not one of the change orders listed."""
    job = _contract_job(books, seed_customer.id)
    r = books.put(
        f"/api/jobs/{job['id']}/contract",
        json={
            "contract_type": "lump_sum",
            "contract_amount": 10000,
            "contingency_amount": 5000,
        },
    )
    assert r.status_code == 200, r.text
    s = _schedule(books, job["id"])
    _approved_co(books, job["id"], funding="contingency")
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert s["change_orders"] == []


def test_a_read_only_sign_in_opens_a_listed_change_order_as_its_pdf(
    books, seed_customer, db_session
):
    """A locked sign-in is never shown the Change orders tab's form, so the
    Open button opens the change order's PDF, which it may read."""
    from app.models.users import User
    from app.services import auth as auth_service

    job = _contract_job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    co = _approved_co(books, job["id"])
    db_session.add(
        User(
            username="readonly-1090-co",
            display_name="Read only",
            password_hash=auth_service.hash_password(_PW0),
            role="readonly",
            is_active=True,
        )
    )
    db_session.commit()
    books.post("/api/auth/logout")
    _sign_in(books, "readonly-1090-co", _PW0)
    listed = books.get(f"/api/billing-schedules/{s['id']}").json()["change_orders"]
    assert [c["id"] for c in listed] == [co["id"]]
    r = books.get(f"/api/change-orders/{co['id']}/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"


def test_a_job_with_no_billing_schedule_still_gets_its_sov_line(books, seed_customer):
    job = _contract_job(books, seed_customer.id)
    co = _approved_co(books, job["id"])
    lines = _sov(books, job["id"])
    assert [(ln["kind"], float(ln["scheduled_value"])) for ln in lines] == [
        ("change_order", 1100.0)
    ]
    assert lines[0]["description"].startswith(co["number"])


def test_a_schedule_made_after_a_change_order_takes_its_line_and_lists_it(
    books, seed_customer
):
    """The change order's schedule of values line is not the job having
    chosen a schedule of values: the schedule is made, the line goes, and the
    change order is listed with it like one approved after."""
    job = _contract_job(books, seed_customer.id)
    earlier = _approved_co(books, job["id"], on="2026-02-01")
    assert len(_sov(books, job["id"])) == 1
    s = _schedule(books, job["id"])
    assert _sov(books, job["id"]) == []
    later = _approved_co(books, job["id"], on="2026-03-01")
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert [c["number"] for c in s["change_orders"]] == [
        earlier["number"],
        later["number"],
    ]
    assert s["total_amount"] == 40000.0 and s["unbilled"] == 40000.0


# ── the customer's PO, attached to the schedule (B5 i) ───────────────


def _upload(client, schedule_id, name="PO-4410.pdf"):
    import io

    return client.post(
        f"/api/attachments/billing_schedule/{schedule_id}",
        files={"file": (name, io.BytesIO(b"%PDF-1.4\n"), "application/pdf")},
    )


def test_the_customers_po_is_attached_to_the_schedule(books, seed_customer, db_session):
    from app.models.attachments import Attachment

    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    r = _upload(books, s["id"])
    assert r.status_code == 201, r.text
    att = r.json()
    listed = books.get(f"/api/attachments/billing_schedule/{s['id']}").json()
    assert [a["filename"] for a in listed] == ["PO-4410.pdf"]
    got = books.get(f"/api/attachments/download/{att['id']}")
    assert got.status_code == 200 and got.content == b"%PDF-1.4\n"
    # a schedule that is not there takes no file
    r = _upload(books, 987654)
    assert r.status_code == 404 and r.json()["detail"] == "Billing schedule not found"
    # the schedule's Activity has the file
    events = books.get(f"/api/activity?type=billing_schedule&id={s['id']}").json()
    assert any("PO-4410.pdf" in e["text"] for e in events["events"]), events
    # deleted, the schedule takes its files with it
    assert books.delete(f"/api/billing-schedules/{s['id']}").status_code == 200
    assert (
        db_session.query(Attachment)
        .filter(Attachment.entity_type == "billing_schedule")
        .count()
        == 0
    )


def test_a_read_only_sign_in_reads_the_po_and_attaches_nothing(
    books, seed_customer, db_session
):
    from app.models.users import User
    from app.services import auth as auth_service

    job = _job(books, seed_customer.id)
    s = _schedule(books, job["id"])
    att = _upload(books, s["id"]).json()
    db_session.add(
        User(
            username="readonly-1090-po",
            display_name="Read only",
            password_hash=auth_service.hash_password(_PW0),
            role="readonly",
            is_active=True,
        )
    )
    db_session.commit()
    books.post("/api/auth/logout")
    _sign_in(books, "readonly-1090-po", _PW0)
    listed = books.get(f"/api/attachments/billing_schedule/{s['id']}")
    assert listed.status_code == 200 and len(listed.json()) == 1
    assert books.get(f"/api/attachments/download/{att['id']}").status_code == 200
    assert _upload(books, s["id"]).status_code == 403
    assert books.delete(f"/api/attachments/{att['id']}").status_code == 403


# ── Ready to Invoice, across every job (B5 ii) ────────────────────────


def _ready(client):
    r = client.get("/api/dashboard/data?ids=ready_to_invoice")
    assert r.status_code == 200, r.text
    return r.json()["ready_to_invoice"]


@pytest.mark.parametrize("company_type", ["business", "construction", "nonprofit"])
def test_ready_to_invoice_is_a_card_on_every_company_type(
    books, seed_customer, company_type
):
    from app.services.dashboard_widgets import DEFAULT_LAYOUT

    r = books.put("/api/settings", json={"company_type": company_type})
    assert r.status_code == 200, r.text
    body = books.get("/api/dashboard/widgets").json()
    assert "ready_to_invoice" in {w["id"] for w in body["widgets"]}
    # offered, as every new card is; the standard overview is unchanged
    assert "ready_to_invoice" not in body["default_order"]
    assert "ready_to_invoice" not in DEFAULT_LAYOUT
    assert _ready(books) == {"count": 0, "total": 0.0, "items": []}


def test_ready_to_invoice_lists_every_ready_milestone_on_every_job(
    books, seed_customer
):
    first = _job(books, seed_customer.id, name="Switchgear order")
    second = _job(books, seed_customer.id, name="Pump skid")
    a = _schedule(books, first["id"])
    b = _schedule(
        books,
        second["id"],
        milestones=[{"description": "Deposit", "amount": "500.00", "event": "Award"}],
        po_number="PO-77",
    )
    b = _complete(books, b, _by_no(b)[1], on="2026-01-20")
    a = _complete(books, a, _by_no(a)[2], on="2026-02-10")
    ready = _ready(books)
    customer = seed_customer.name
    assert ready["count"] == 3 and ready["total"] == 20500.0
    # the longest waiting first, with the day each became ready: a date
    # milestone on its date, an event milestone on the day it was marked
    assert [
        (r["customer"], r["job"], r["po_number"], r["milestone"], r["amount"])
        + (r["ready_on"],)
        for r in ready["items"]
    ] == [
        (customer, "Switchgear order", "PO-4410", "25% upon order", 10000.0)
        + ("2026-01-05",),
        (customer, "Pump skid", "PO-77", "Deposit", 500.0, "2026-01-20"),
        (customer, "Switchgear order", "PO-4410", "25% upon drawing approval")
        + (10000.0, "2026-02-10"),
    ]
    assert {r["job_id"] for r in ready["items"]} == {first["id"], second["id"]}
    # the API's own status=ready filter answers the same schedules
    listed = books.get("/api/billing-schedules?status=ready").json()
    assert {s["id"] for s in listed} == {a["id"], b["id"]}
    # invoiced, a milestone leaves the list
    _invoice(books, b, _by_no(b)[1])
    ready = _ready(books)
    assert [r["milestone"] for r in ready["items"]] == [
        "25% upon order",
        "25% upon drawing approval",
    ]
    m = _by_no(books.get(f"/api/billing-schedules/{a['id']}").json())
    assert m[1]["ready_on"] == "2026-01-05" and m[3]["ready_on"] is None


# ── Complete (B6) ──────────────────────────────────────────────────────


def test_a_schedule_reads_complete_once_every_milestone_is_invoiced(
    books, seed_customer
):
    job = _job(books, seed_customer.id)
    s = _schedule(
        books,
        job["id"],
        milestones=[ORDER, DRAWINGS],
        total_amount="20000.00",
    )
    assert s["status"] == "open"
    _invoice(books, s, _by_no(s)[1])
    s = _complete(books, s, _by_no(s)[2])
    assert s["status"] == "open"
    last = _invoice(books, s, _by_no(s)[2])
    s = last["schedule"]
    assert s["status"] == "complete"
    assert books.get(f"/api/billing-schedules/{s['id']}").json()["status"] == (
        "complete"
    )
    # complete is not deletable while its invoices stand
    assert books.delete(f"/api/billing-schedules/{s['id']}").status_code == 409
    # a void takes it out of Complete
    r = books.post(f"/api/invoices/{last['invoice_id']}/void")
    assert r.status_code == 200, r.text
    s = books.get(f"/api/billing-schedules/{s['id']}").json()
    assert s["status"] == "open"
    assert _by_no(s)[2]["status"] == "ready"


def test_a_schedule_with_no_milestones_is_not_complete(books, seed_customer):
    job = _job(books, seed_customer.id)
    assert _schedule(books, job["id"], milestones=[])["status"] == "open"


# ── the page's new parts ──────────────────────────────────────────────


def test_the_page_lists_change_orders_attaches_the_po_and_says_complete():
    src = (JS / "billing_schedule.js").read_text(encoding="utf-8")
    assert (
        "Approved change orders are billed on their own invoices. They are not "
        "part of this schedule: not in the PO value, invoiced, left to bill, "
        "paid or unpaid." in src
    )
    assert "InvoicesPage.attachmentsPanelHtml('billing_schedule', s.id)" in src
    assert "InvoicesPage.loadAttachments('billing_schedule', s.id)" in src
    assert "s.status === 'complete'" in src and ">Complete</span>" in src
    # Complete says every milestone is invoiced, and names any PO value left
    # on no milestone
    assert "of the PO value is on no milestone" in src
    assert "await JobsPage.coEdit(id);" in src
    # a locked sign-in, or a company with no Change orders tab, opens the PDF
    opener = src[src.index("async openChangeOrder(id) {") :]
    opener = opener[: opener.index("\n    },")]
    assert "if (locked || !JobsPage.tabLabels().changeorders) {" in opener
    assert "window.open(`/api/change-orders/${Number(id)}/pdf`, '_blank');" in opener
    assert opener.index("window.open(") < opener.index("JobsPage.setTab(")
    dash = (JS / "dashboard.js").read_text(encoding="utf-8")
    assert "ready_to_invoice(d) {" in dash
    assert 'href="#/jobs/${Number(r.job_id)}?tab=billing"' in dash
    jobs = (JS / "jobs.js").read_text(encoding="utf-8")
    assert "const asked = query && query.tab;" in jobs
    # ?tab= is used once and taken off the address
    assert "if (asked || (q.start_date || '') !== (dates.start_date || '')" in jobs
    assert "qs.set('tab'" not in jobs
