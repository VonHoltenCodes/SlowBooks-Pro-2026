"""A nonprofit's milestone invoice prints its award number as "Award #",
the same name the grant's Billing schedule tab gives it; a program-fee
invoice keeps the customer's "PO #", and a business prints "PO #" as
before. On a grant's cost rows, the "billed on" words name each document
that billed the cost by its printed name (a pledge or an invoice); a
business keeps "invoice N"."""

import pytest

from tests.test_bill_job_costs_1206 import (  # noqa: F401  (books is a fixture)
    _cost_line,
    _invoice,
    _tree_lines,
    books,
)
from tests.test_billing_schedule_1090 import _invoice as _bill_milestone
from tests.test_billing_schedule_1090 import _job, _schedule

AWARD_ROW = '<th scope="row">Award #:</th><td class="po">PO-4410</td>'
PO_ROW = '<th scope="row">PO #:</th><td class="po">PO-4410</td>'
DUE_NOW = {
    "description": "Year 1 payment",
    "amount": "500.00",
    "due_date": "2026-01-05",
}


def _nonprofit(client):
    r = client.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text


def _printed(client, invoice_id):
    r = client.get(f"/api/invoices/{invoice_id}/print-preview")
    assert r.status_code == 200, r.text
    return r.text


def _milestone_invoice(client, customer_id):
    job = _job(client, customer_id, name="Literacy grant")
    s = _schedule(client, job["id"], milestones=[DUE_NOW], total_amount="500.00")
    return _bill_milestone(client, s, s["milestones"][0])["invoice_id"]


def _program_fee(client, customer_id):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer_id,
            "date": "2026-02-11",
            "tax_rate": "0",
            "po_number": "PO-4410",
            "lines": [{"description": "Hall rental", "quantity": 1, "rate": "100"}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_a_nonprofits_milestone_invoice_prints_award(
    client, seed_accounts, seed_customer
):
    _nonprofit(client)
    html = _printed(client, _milestone_invoice(client, seed_customer.id))
    assert ">INVOICE<" in html
    assert AWARD_ROW in html and "PO #:" not in html


def test_a_voided_milestone_invoice_still_prints_award(
    client, seed_accounts, seed_customer
):
    """The void frees the milestone; the voided document's reprint keeps
    naming the award number "Award #"."""
    _nonprofit(client)
    invoice_id = _milestone_invoice(client, seed_customer.id)
    r = client.post(f"/api/invoices/{invoice_id}/void")
    assert r.status_code == 200, r.text
    html = _printed(client, invoice_id)
    assert AWARD_ROW in html and "PO #:" not in html


def test_a_voided_business_milestone_invoice_prints_po(
    client, seed_accounts, seed_customer
):
    invoice_id = _milestone_invoice(client, seed_customer.id)
    assert client.post(f"/api/invoices/{invoice_id}/void").status_code == 200
    html = _printed(client, invoice_id)
    assert PO_ROW in html and "Award #" not in html


def test_a_nonprofits_program_fee_keeps_po(client, seed_accounts, seed_customer):
    _nonprofit(client)
    html = _printed(client, _program_fee(client, seed_customer.id))
    assert PO_ROW in html and "Award #" not in html


def test_a_business_milestone_invoice_prints_po_as_before(
    client, seed_accounts, seed_customer
):
    for invoice_id in (
        _milestone_invoice(client, seed_customer.id),
        _program_fee(client, seed_customer.id),
    ):
        html = _printed(client, invoice_id)
        assert PO_ROW in html and "Award #" not in html


def test_the_label_needs_a_saved_invoice_and_a_nonprofit():
    from types import SimpleNamespace

    from app.services.donor_documents import invoice_po_label
    from app.services.terminology import Terms

    unsaved = SimpleNamespace(id=None, po_number="PO-4410")
    assert invoice_po_label(unsaved, Terms("nonprofit")) == "PO #"
    # an invoice outside a session (a preview built by hand) has no milestone
    loose = SimpleNamespace(id=7, po_number="PO-4410")
    assert invoice_po_label(loose, Terms("nonprofit")) == "PO #"
    assert invoice_po_label(loose, Terms("business")) == "PO #"


def _billed_on(client, job_id):
    line = _tree_lines(client, job_id)["Framing review"]
    return line["billed"], line["billed_on"]


@pytest.mark.parametrize(
    "pledges, words",
    [
        ((False,), "invoice {0}"),
        ((True,), "pledge {0}"),
        ((False, False), "invoices {0} and {1}"),
        ((True, True), "pledges {0} and {1}"),
        ((True, False), "pledge {0} and invoice {1}"),
    ],
)
def test_a_grants_cost_is_billed_on_each_documents_own_name(
    client, books, pledges, words  # noqa: F811
):
    _nonprofit(client)
    numbers = [
        _invoice(client, books["customer"], [_cost_line(books, 100)], is_pledge=pledge)[
            "invoice_number"
        ]
        for pledge in pledges
    ]
    assert _billed_on(client, books["job"]) == ("part", words.format(*numbers))


def test_a_business_cost_is_billed_on_invoices_as_before(client, books):  # noqa: F811
    numbers = [
        _invoice(client, books["customer"], [_cost_line(books, 100)])["invoice_number"]
        for _ in range(2)
    ]
    assert _billed_on(client, books["job"]) == (
        "part",
        f"invoices {numbers[0]} and {numbers[1]}",
    )
