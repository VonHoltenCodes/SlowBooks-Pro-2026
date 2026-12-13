"""Retainage report rows for a sub's bill whose retainage was typed in by hand
(#1453). The bill's retainage is held on its own job as one row: nothing
under "No job", nothing shown as released, and the totals still equal the
Balance Sheet's Retainage Payable."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.transactions import TransactionLine
from app.services.retainage_report import retainage_report


def _construction(client):
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text


def _vendor(client, name="Ridge Framing"):
    r = client.post("/api/vendors", json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _job(client, customer_id, name="Elm Street"):
    r = client.post("/api/jobs", json={"customer_id": customer_id, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def _bill(client, vendor_id, account_id, *, header_job=None, line_job=None, **extra):
    body = {
        "vendor_id": vendor_id,
        "date": "2026-09-10",
        "retainage_held": 50,
        "lines": [
            {
                "description": "Framing draw",
                "amount": 500,
                "account_id": account_id,
                "job_id": line_job,
            }
        ],
        **extra,
    }
    if header_job is not None:
        body["job_id"] = header_job
    r = client.post("/api/bills", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _payable_book(db):
    acct = db.query(Account).filter(Account.name == "Retainage Payable").one()
    rows = db.query(TransactionLine).filter_by(account_id=acct.id).all()
    return sum(
        (Decimal(str(r.credit)) - Decimal(str(r.debit)) for r in rows), Decimal("0")
    )


@pytest.mark.parametrize("header", [False, True], ids=["line-job", "header-job"])
def test_hand_entered_retainage_is_one_row_on_its_job(
    client, db_session, seed_accounts, seed_customer, header
):
    _construction(client)
    job = _job(client, seed_customer.id)
    v = _vendor(client)
    bill = _bill(
        client,
        v["id"],
        seed_accounts["5100"].id,
        header_job=job["id"] if header else None,
        line_job=job["id"],
    )

    r = client.get("/api/reports/retainage?as_of=2026-09-30")
    assert r.status_code == 200, r.text
    data = r.json()
    rows = data["payable"]["rows"]
    assert rows == [
        {
            "job_id": job["id"],
            "job_name": job["name"],
            "vendor_id": v["id"],
            "vendor_name": v["name"],
            "document": bill["bill_number"],
            "kind": "bill",
            "held": 50.0,
            "released": 0.0,
            "outstanding": 50.0,
        }
    ]
    assert data["payable"]["totals"] == {
        "held": 50.0,
        "released": 0.0,
        "outstanding": 50.0,
    }
    assert [j["job_id"] for j in data["jobs"]] == [job["id"]]
    assert data["receivable"]["rows"] == []
    # the totals still tie to the ledger, which the report does not move
    assert data["books"]["payable"] == 50.0
    assert _payable_book(db_session) == Decimal("50.00")

    # one job's run and the job's tiles read the same
    one = client.get(f"/api/reports/retainage?as_of=2026-09-30&job_id={job['id']}")
    assert one.json()["payable"]["rows"] == rows

    csv = client.get("/api/reports/retainage/csv?as_of=2026-09-30")
    assert csv.status_code == 200
    assert "No job" not in csv.text
    assert "Journal entries and other" not in csv.text


def test_the_pdf_renders_for_a_bill_with_its_job_on_the_lines(
    client, db_session, seed_accounts, seed_customer
):
    """Its own test: the PDF needs WeasyPrint, which the Windows CI image
    does not carry, and the row checks above must still run there."""
    _construction(client)
    job = _job(client, seed_customer.id)
    v = _vendor(client)
    _bill(
        client, v["id"], seed_accounts["5100"].id, header_job=None, line_job=job["id"]
    )
    pdf = client.get("/api/reports/retainage/pdf?as_of=2026-09-30")
    assert pdf.status_code == 200


def test_a_bill_split_across_jobs_and_no_job_places_each_part(
    client, db_session, seed_accounts, seed_customer
):
    """Lines on two jobs and one on none: each job holds its share of the
    retainage, and only the untagged line's share is under "No job"."""
    _construction(client)
    a = _job(client, seed_customer.id, "Elm Street")
    b = _job(client, seed_customer.id, "Oak Avenue")
    v = _vendor(client)
    acct = seed_accounts["5100"].id
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": v["id"],
            "date": "2026-09-10",
            "retainage_held": 100,
            "lines": [
                {
                    "description": "A",
                    "amount": 500,
                    "account_id": acct,
                    "job_id": a["id"],
                },
                {
                    "description": "B",
                    "amount": 300,
                    "account_id": acct,
                    "job_id": b["id"],
                },
                {"description": "Shop", "amount": 200, "account_id": acct},
            ],
        },
    )
    assert r.status_code == 201, r.text

    data = retainage_report(db_session, date(2026, 9, 30))
    by = {(row["job_id"], row["kind"]): row for row in data["payable"]["rows"]}
    assert by[(a["id"], "bill")]["held"] == 50.0
    assert by[(b["id"], "bill")]["held"] == 30.0
    assert by[(None, "other")]["held"] == 20.0
    assert set(by) == {(a["id"], "bill"), (b["id"], "bill"), (None, "other")}
    assert all(row["released"] == 0.0 for row in data["payable"]["rows"])
    assert data["payable"]["totals"]["outstanding"] == 100.0
    assert data["books"]["payable"] == 100.0


def test_a_voided_hand_entered_bill_leaves_no_rows(
    client, db_session, seed_accounts, seed_customer
):
    _construction(client)
    job = _job(client, seed_customer.id)
    v = _vendor(client)
    bill = _bill(client, v["id"], seed_accounts["5100"].id, line_job=job["id"])
    vr = client.post(f"/api/bills/{bill['id']}/void")
    assert vr.status_code == 200, vr.text

    data = retainage_report(db_session, date(2026, 9, 30))
    assert data["payable"]["rows"] == []
    assert data["jobs"] == []
    assert data["books"]["payable"] == 0.0
    assert _payable_book(db_session) == Decimal("0.00")


def test_a_jobless_journal_to_retainage_payable_still_shows_as_other(
    client, db_session, seed_accounts, seed_customer
):
    """A journal entry posted straight to 2050 with no job is still its own
    row beside a hand-entered bill's."""
    _construction(client)
    job = _job(client, seed_customer.id)
    v = _vendor(client)
    _bill(client, v["id"], seed_accounts["5100"].id, line_job=job["id"])
    acct = db_session.query(Account).filter(Account.name == "Retainage Payable").one()
    r = client.post(
        "/api/journal",
        json={
            "date": "2026-09-12",
            "description": "Retainage reclass",
            "lines": [
                {"account_id": seed_accounts["5100"].id, "debit": 20, "credit": 0},
                {"account_id": acct.id, "debit": 0, "credit": 20},
            ],
        },
    )
    assert r.status_code in (200, 201), r.text

    data = retainage_report(db_session, date(2026, 9, 30))
    by = {(row["job_id"], row["kind"]): row for row in data["payable"]["rows"]}
    assert by[(job["id"], "bill")]["held"] == 50.0
    assert by[(None, "other")]["held"] == 20.0
    assert (job["id"], "other") not in by
    assert data["payable"]["totals"]["outstanding"] == 70.0
    assert data["books"]["payable"] == 70.0
