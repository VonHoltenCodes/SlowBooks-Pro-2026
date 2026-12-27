"""Bill job costs (#1206): a credit card charge on a job is billed to the
job's customer as a bill or an expense line is, through the same records.
"""

from decimal import Decimal

import pytest

from app.models.transactions import Transaction, TransactionLine
from app.services import job_cost_billing

D = Decimal


def _post(client, url, body, status=201):
    r = client.post(url, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _charge_body(books, **extra):
    return {
        "date": "2026-11-05",
        "payee": "Lumber yard",
        "account_id": books["account"],
        "amount": 120,
        "reference": "CC-9",
        "memo": "Blocking",
        "job_id": books["job"],
        "is_billable": True,
        **extra,
    }


def _charge(client, books, **extra):
    return _post(client, "/api/cc-charges", _charge_body(books, **extra))[
        "transaction_id"
    ]


def _waiting(client, books, **params):
    r = client.get(f"/api/jobs/{books['job']}/unbilled-costs", params=params)
    assert r.status_code == 200, r.text
    return r.json()["costs"]


def _line(books, amount, **extra):
    return {
        "description": "Blocking",
        "quantity": 1,
        "rate": amount,
        "billed_costs": [{"transaction_line_id": books["line"], "amount": amount}],
        **extra,
    }


def _invoice(client, books, lines, status=201):
    return _post(
        client,
        "/api/invoices",
        {
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "tax_rate": 0,
            "lines": lines,
        },
        status,
    )


def _detail(r):
    d = r.json()["detail"]
    return d["message"] if isinstance(d, dict) else d


@pytest.fixture
def books(client, seed_accounts, seed_customer):
    job = _post(client, "/api/jobs", {"customer_id": seed_customer.id, "name": "Porch"})
    out = {
        "customer": seed_customer.id,
        "job": job["id"],
        "account": seed_accounts["6000"].id,
        "bank": seed_accounts["1000"].id,
    }
    out["charge"] = _charge(client, out)
    out["line"] = _waiting(client, out)[0]["transaction_line_id"]
    return out


def test_a_billable_charge_on_a_job_is_offered(client, db_session, books):
    (cost,) = _waiting(client, books)
    assert (cost["source"], cost["document_id"]) == ("cc_charge", books["charge"])
    assert cost["label"] == "Card charge CC-9 to Lumber yard of 2026-11-05"
    assert (cost["vendor_name"], cost["number"]) == ("Lumber yard", "CC-9")
    assert cost["description"] == "Blocking" and cost["bill_line_id"] is None
    assert (cost["amount"], cost["billed"], cost["unbilled"]) == (120, 0, 120)
    # the mark is the cost's line's, never the card's
    marked = (
        db_session.query(TransactionLine)
        .filter(TransactionLine.transaction_id == books["charge"])
        .filter(TransactionLine.is_billable.is_(True))
        .all()
    )
    assert [ln.id for ln in marked] == [books["line"]] and marked[0].debit == 120


def test_a_charge_not_ticked_or_on_no_job_or_voided_is_not_offered(client, books):
    _charge(client, books, is_billable=False)
    plain = _charge_body(books)
    del plain["is_billable"]
    _post(client, "/api/cc-charges", plain)
    _charge(client, books, job_id=None)
    gone = _charge(client, books, payee=None, reference=None, memo=None)
    # a charge with no payee names none
    nameless = next(c for c in _waiting(client, books) if c["document_id"] == gone)
    assert nameless["vendor_name"] == ""
    assert nameless["label"] == "Card charge of 2026-11-05"
    assert client.post(f"/api/cc-charges/{gone}/void").status_code == 200
    assert [c["document_id"] for c in _waiting(client, books)] == [books["charge"]]
    everywhere = client.get("/api/reports/unbilled-job-costs").json()
    assert everywhere["count"] == 1


def test_it_is_billed_in_part_and_the_rest_later(client, db_session, books):
    before = db_session.query(Transaction).count()
    inv = _invoice(client, books, [_line(books, 50)])
    assert inv["lines"][0]["job_id"] == books["job"]
    # the invoice's own posting and nothing more
    assert db_session.query(Transaction).count() == before + 1
    (cost,) = _waiting(client, books)
    assert (cost["billed"], cost["unbilled"]) == (50, 70)
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "tax_rate": 0,
            "lines": [_line(books, 70.01)],
        },
    )
    assert r.status_code == 409
    assert _detail(r) == (
        "Card charge CC-9 to Lumber yard of 2026-11-05 has 70.00 left to bill; "
        "70.01 was asked."
    )
    _invoice(client, books, [_line(books, 70)])
    assert _waiting(client, books) == []
    (done,) = _waiting(client, books, include_billed=True)
    assert (done["billed"], done["unbilled"]) == (120, 0)


def test_it_comes_back_when_its_line_is_removed_or_the_invoice_voided(client, books):
    inv = _invoice(client, books, [_line(books, 120)])
    assert _waiting(client, books) == []
    r = client.put(
        f"/api/invoices/{inv['id']}",
        json={
            "lines": [
                {
                    "description": "Labor",
                    "quantity": 1,
                    "rate": 80,
                    "billed_costs": [],
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert _waiting(client, books)[0]["unbilled"] == 120
    again = _invoice(client, books, [_line(books, 120)])
    assert _waiting(client, books) == []
    assert client.post(f"/api/invoices/{again['id']}/void").status_code == 200
    assert _waiting(client, books)[0]["unbilled"] == 120


def test_a_billed_charge_cannot_be_voided_or_changed(client, db_session, books):
    inv = _invoice(client, books, [_line(books, 30)])
    before = db_session.query(Transaction).count()
    said = (
        f"This card charge is billed to the customer on invoice "
        f"{inv['invoice_number']}. Take it off that invoice, or void the "
        "invoice, first."
    )
    r = client.post(f"/api/cc-charges/{books['charge']}/void")
    assert r.status_code == 409 and _detail(r) == said
    r = client.post(
        f"/api/cc-charges/{books['charge']}/replace",
        json=_charge_body(books, amount=90),
    )
    assert r.status_code == 409 and _detail(r) == said
    assert db_session.query(Transaction).count() == before
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    r = client.post(
        f"/api/cc-charges/{books['charge']}/replace",
        json=_charge_body(books, amount=90),
    )
    assert r.status_code in (200, 201), r.text
    # the replacement is the one waiting
    (cost,) = _waiting(client, books)
    assert (cost["document_id"], cost["unbilled"]) == (r.json()["transaction_id"], 90)
    assert client.post(f"/api/cc-charges/{cost['document_id']}/void").status_code == 200


def test_a_charge_not_marked_or_voided_is_refused_on_an_invoice(
    client, db_session, books
):
    def line_of(charge):
        return next(
            ln.id for ln in db_session.get(Transaction, charge).lines if ln.debit > 0
        )

    plain = line_of(_charge(client, books, is_billable=False))
    r = _invoice(client, {**books, "line": plain}, [_line({"line": plain}, 5)], 409)
    assert "Change the card charge and tick Billable" in str(r["detail"])
    gone = _charge(client, books)
    client.post(f"/api/cc-charges/{gone}/void")
    r = _invoice(client, books, [_line({"line": line_of(gone)}, 5)], 409)
    assert "is voided and cannot be billed" in str(r["detail"])


def test_the_report_and_job_profitability_count_it(client, books):
    _invoice(client, books, [_line(books, 20)])
    data = client.get("/api/reports/unbilled-job-costs").json()
    assert [c["source"] for c in data["jobs"][0]["costs"]] == ["cc_charge"]
    assert (data["total_amount"], data["total_billed"], data["total_unbilled"]) == (
        120,
        20,
        100,
    )
    csv = client.get("/api/reports/unbilled-job-costs/csv").text
    assert "Card charge CC-9" in csv and "Expense CC-9" not in csv
    r = client.get(
        "/api/reports/job-profitability?start_date=2026-01-01&end_date=2026-12-31"
    )
    assert D(str(r.json()["total_unbilled"])) == 100


def _tree_lines(client, job_id):
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("kind") == "cost" and "transaction_id" in node:
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(client.get(f"/api/jobs/{job_id}/cost-tree").json())
    return found


def test_the_job_page_marks_it_and_reclassify_leaves_it(client, db_session, books):
    (line,) = _tree_lines(client, books["job"])
    assert line["is_billable"] is True and line["billed"] is None
    posted = db_session.get(TransactionLine, books["line"])
    txn = db_session.get(Transaction, books["charge"])
    assert job_cost_billing.line_is_billed(db_session, posted, txn) is False
    inv = _invoice(client, books, [_line(books, 50)])
    (line,) = _tree_lines(client, books["job"])
    assert line["billed"] == "part"
    assert line["billed_on"] == f"invoice {inv['invoice_number']}"
    assert job_cost_billing.line_is_billed(db_session, posted, txn) is True
    _invoice(client, books, [_line(books, 70)])
    (line,) = _tree_lines(client, books["job"])
    assert line["billed"] == "billed"


def test_the_invoices_activity_names_the_charge(client, books):
    inv = _invoice(client, books, [_line(books, 50)])
    r = client.get(f"/api/activity?type=invoice&id={inv['id']}")
    assert r.status_code == 200, r.text
    assert "Job cost billed: Card charge CC-9 of 2026-11-05, $50.00" in r.text


def test_an_expense_and_a_charge_wait_together(client, books):
    _post(
        client,
        "/api/expenses",
        {
            "date": "2026-11-04",
            "payee": "Print shop",
            "paid_from_account_id": books["bank"],
            "lines": [
                {
                    "account_id": books["account"],
                    "amount": 45.5,
                    "job_id": books["job"],
                    "is_billable": True,
                }
            ],
        },
    )
    assert [c["source"] for c in _waiting(client, books)] == ["expense", "cc_charge"]
