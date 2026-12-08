"""The release candidate's own "job" words a nonprofit can still read, in
its own words: the Unbilled Job Costs report saved as CSV or PDF, the
refusal of an invoice edit that does not say which billed costs it keeps,
and an invoice's Activity lines about the costs it bills. A business reads
and saves exactly what it did before."""

# ruff: noqa: F811 (each test takes the books fixture imported below)

import pytest

from tests.test_bill_job_costs_1206 import (  # noqa: F401  (the books fixture)
    _age,
    _cost_line,
    _invoice,
    _put,
    books,
)

WORDS = {
    "nonprofit": {
        "title": "Unbilled Grant Costs",
        "header": "Donor,Grant,Date",
        "file": "unbilled-grant-costs_all",
        "cost": "Grant cost",
        "refusal": "bills grant costs",
        "every": "take every grant cost off",
    },
    "business": {
        "title": "Unbilled Job Costs",
        "header": "Customer,Job,Date",
        "file": "unbilled-job-costs_all",
        "cost": "Job cost",
        "refusal": "This invoice bills job costs",
        "every": "take every job cost off",
    },
}


def _said(client, invoice_id):
    """What each save said of billed costs, the newest save first, in
    either company's words."""
    r = client.get(f"/api/activity?type=invoice&id={invoice_id}")
    assert r.status_code == 200, r.text
    per_event = [
        [d for d in e["details"] if " cost billed" in d or " cost no longer" in d]
        for e in r.json()["events"]
    ]
    return [said for said in per_event if said]


def _as(client, mode):
    r = client.put("/api/settings", json={"company_type": mode})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("mode", list(WORDS))
def test_the_unbilled_report_saves_in_the_companys_words(client, books, mode):
    _as(client, mode)
    words = WORDS[mode]
    r = client.get("/api/reports/unbilled-job-costs/csv")
    assert r.status_code == 200, r.text
    assert words["title"] in r.text
    assert words["header"] in r.text
    assert f"{words['file']}.csv" in r.headers["content-disposition"]
    if mode == "nonprofit":
        assert "Unbilled Job Costs" not in r.text
        assert "Customer,Job" not in r.text
    # the names in it are the user's, as typed
    assert "Test Customer,Lakeside remodel," in r.text
    assert "Total Test Customer: Lakeside remodel" in r.text


@pytest.mark.parametrize("mode", list(WORDS))
def test_the_unbilled_report_prints_and_names_its_pdf_in_the_companys_words(
    client, books, mode
):
    _as(client, mode)
    words = WORDS[mode]
    r = client.get("/api/reports/unbilled-job-costs/print?as_of=2026-12-31")
    assert r.status_code == 200, r.text
    assert words["title"] in r.text
    if mode == "nonprofit":
        assert "Unbilled Job Costs" not in r.text
    r = client.get("/api/reports/unbilled-job-costs/pdf")
    assert r.status_code == 200, r.text
    assert f"{words['file']}.pdf" in r.headers["content-disposition"]


@pytest.mark.parametrize("mode", list(WORDS))
def test_lines_resent_without_their_costs_are_refused_in_the_companys_words(
    client, books, mode
):
    _as(client, mode)
    words = WORDS[mode]
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    plain = [{"description": "Framing review", "quantity": 1, "rate": 300}]
    r = _put(client, inv["id"], {"lines": plain}, 409)
    detail = r.json()["detail"]
    assert detail["code"] == "billed_costs_missing"
    assert words["refusal"] in detail["message"]
    assert words["every"] in detail["message"]
    # the API's own field names are not words to swap
    assert "billed_costs" in detail["message"]
    assert "release_billed_costs: true" in detail["message"]
    if mode == "nonprofit":
        assert "job" not in detail["message"].lower()


@pytest.mark.parametrize("mode", list(WORDS))
def test_the_invoices_activity_names_billed_costs_in_the_companys_words(
    client, db_session, books, mode
):
    _as(client, mode)
    cost = WORDS[mode]["cost"]
    inv = _invoice(
        client,
        books["customer"],
        [
            _cost_line(books, 300),
            {
                "description": "Prints",
                "quantity": 1,
                "rate": 45.5,
                "billed_costs": [
                    {"transaction_line_id": books["expense_line"], "amount": 45.5}
                ],
            },
        ],
    )
    assert _said(client, inv["id"]) == [
        [
            f"{cost} billed: Bill SC-77 line 1, $300.00",
            f"{cost} billed: Expense 1042 of 2026-11-04, $45.50",
        ]
    ]
    _age(db_session)
    lines = [
        {
            k: ln[k]
            for k in ("description", "quantity", "rate", "job_id", "billed_costs")
        }
        for ln in inv["lines"]
    ]
    lines[1]["billed_costs"] = []
    _put(client, inv["id"], {"lines": lines})
    assert _said(client, inv["id"])[0] == [
        f"{cost} no longer billed: Expense 1042 of 2026-11-04, $45.50"
    ]


FIRST_WORDS = {
    "nonprofit": "Grant costs are billed on a pledge in the company's own currency. ",
    "business": "Job costs are billed on an invoice in the company's own currency. "
    "Take the job costs off this invoice",
}


@pytest.mark.parametrize("mode", list(FIRST_WORDS))
def test_costs_on_an_invoice_in_another_currency_are_refused_in_sentence_capitals(
    client, books, mode
):
    _as(client, mode)
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "tax_rate": 0,
            "currency": "CAD",
            "exchange_rate": 1.35,
            "lines": [_cost_line(books, 5)],
        },
    )
    assert r.status_code == 400, r.text
    said = r.json()["detail"]
    assert said.startswith(FIRST_WORDS[mode]), said
    if mode == "nonprofit":
        assert "Grant Costs" not in said
        assert "take the grant costs off" in said.lower()
        assert "job" not in said.lower()
