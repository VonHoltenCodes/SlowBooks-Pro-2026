"""Bill job costs (#1206): a bill line or an expense line marked billable on
a job is put on that customer's invoice, in whole or in part, and the books
know what has been billed.

An invoice line names the costs it bills (`billed_costs`); each is a record
in invoice_line_costs and never a posting. What a cost has left is its
amount less what is billed, so it is never offered or accepted past that.
Voiding the invoice, or saving it without the line, lets the cost go. While
a cost is billed, its bill or expense cannot be voided, and a bill's edit
keeps the billed line.
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.models.audit import AuditLog
from app.models.invoices import Invoice, InvoiceLineCost
from app.models.transactions import Transaction, TransactionLine

D = Decimal


def _post(client, url, body, status=201):
    r = client.post(url, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _job(client, customer_id, name="Lakeside remodel"):
    return _post(client, "/api/jobs", {"customer_id": customer_id, "name": name})


def _bill(client, vendor_id, lines, **extra):
    return _post(
        client,
        "/api/bills",
        {"vendor_id": vendor_id, "date": "2026-11-03", "lines": lines, **extra},
    )


def _expense(client, books, lines, **extra):
    return _post(
        client,
        "/api/expenses",
        {
            "date": "2026-11-04",
            "payee": "Print shop",
            "paid_from_account_id": books["bank"],
            "lines": lines,
            **extra,
        },
    )


def _invoice(client, customer_id, lines, status=201, **extra):
    return _post(
        client,
        "/api/invoices",
        {
            "customer_id": customer_id,
            "date": "2026-11-10",
            "tax_rate": 0,
            "lines": lines,
            **extra,
        },
        status,
    )


def _unbilled(client, job_id, **params):
    r = client.get(f"/api/jobs/{job_id}/unbilled-costs", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _detail(r):
    d = r.json()["detail"]
    return d["message"] if isinstance(d, dict) else d


@pytest.fixture
def books(client, seed_accounts, seed_customer):
    """A job with three costs waiting: two lines of one bill (300.00 and
    80.00, the second not billable) and one expense line (45.50)."""
    vendor = _post(client, "/api/vendors", {"name": "Structural consultant"})
    job = _job(client, seed_customer.id)
    expense_account = seed_accounts["6000"].id
    bill = _bill(
        client,
        vendor["id"],
        [
            {
                "description": "Framing review",
                "account_id": expense_account,
                "quantity": 1,
                "rate": 300,
                "job_id": job["id"],
                "is_billable": True,
            },
            {
                "description": "Office copy",
                "account_id": expense_account,
                "quantity": 1,
                "rate": 80,
                "job_id": job["id"],
            },
        ],
        bill_number="SC-77",
    )
    out = {
        "customer": seed_customer.id,
        "vendor": vendor["id"],
        "job": job["id"],
        "account": expense_account,
        "bank": seed_accounts["1000"].id,
        "bill": bill["id"],
        "bill_line": bill["lines"][0]["id"],
        "plain_line": bill["lines"][1]["id"],
    }
    _expense(
        client,
        out,
        [
            {
                "account_id": expense_account,
                "amount": 45.50,
                "description": "Plan prints",
                "job_id": job["id"],
                "is_billable": True,
            }
        ],
        reference="1042",
    )
    costs = _unbilled(client, job["id"])["costs"]
    out["expense_line"] = next(c for c in costs if c["source"] == "expense")[
        "transaction_line_id"
    ]
    out["expense"] = next(c for c in costs if c["source"] == "expense")["document_id"]
    return out


def _cost_line(books, amount, rate=None, markup=0, **extra):
    return {
        "description": "Framing review",
        "quantity": 1,
        "rate": rate if rate is not None else amount,
        "billed_costs": [
            {"bill_line_id": books["bill_line"], "amount": amount, "markup_pct": markup}
        ],
        **extra,
    }


# ── what is waiting ────────────────────────────────────────────────────────


def test_the_job_lists_its_billable_costs_and_nothing_else(client, books):
    got = _unbilled(client, books["job"])
    assert got["count"] == 2 and got["customer_id"] == books["customer"]
    assert D(str(got["total_unbilled"])) == D("345.50")
    bill, expense = got["costs"]
    assert (bill["source"], bill["bill_line_id"]) == ("bill", books["bill_line"])
    assert bill["vendor_name"] == "Structural consultant"
    assert bill["number"] == "SC-77" and bill["label"] == "Bill SC-77 line 1"
    assert bill["description"] == "Framing review"
    assert (bill["amount"], bill["billed"], bill["unbilled"]) == (300, 0, 300)
    assert expense["source"] == "expense" and expense["number"] == "1042"
    assert expense["vendor_name"] == "Print shop"
    assert expense["description"] == "Plan prints" and expense["unbilled"] == 45.5
    # the bill's line that is not billable is not a cost to bill
    assert books["plain_line"] not in {c["bill_line_id"] for c in got["costs"]}
    assert client.get("/api/jobs/999999/unbilled-costs").status_code == 404
    r = client.get(f"/api/jobs/{books['job']}/unbilled-costs?jobid=3")
    assert r.status_code == 422


def test_a_voided_bill_or_expense_is_not_offered(client, books):
    assert client.post(f"/api/bills/{books['bill']}/void").status_code == 200
    assert client.post(f"/api/expenses/{books['expense']}/void").status_code == 200
    assert _unbilled(client, books["job"])["costs"] == []


# ── billing ────────────────────────────────────────────────────────────────


def test_a_cost_billed_whole_is_recorded_and_no_longer_waiting(
    client, db_session, books
):
    before = db_session.query(Transaction).count()
    inv = _invoice(
        client, books["customer"], [_cost_line(books, 300, rate=330, markup=10)]
    )
    line = inv["lines"][0]
    assert line["billed_costs"] == [
        {
            "bill_line_id": books["bill_line"],
            "transaction_line_id": None,
            "amount": "300.00",
            "markup_pct": "10.0000",
        }
    ]
    # the line is put on the cost's job, and charges its own rate
    assert line["job_id"] == books["job"] and inv["total"] == "330.00"
    # one posting, the invoice's own: the link posts nothing
    assert db_session.query(Transaction).count() == before + 1
    left = _unbilled(client, books["job"])["costs"]
    assert [c["source"] for c in left] == ["expense"]
    with_billed = _unbilled(client, books["job"], include_billed=True)["costs"]
    done = next(c for c in with_billed if c["source"] == "bill")
    assert (done["billed"], done["unbilled"]) == (300, 0)
    # the read gives the links back
    got = client.get(f"/api/invoices/{inv['id']}").json()
    assert got["lines"][0]["billed_costs"] == line["billed_costs"]
    # each link is in the audit log
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "invoice_line_costs", AuditLog.action == "INSERT"
        )
        .count()
        == 1
    )


def test_a_cost_is_billed_in_part_and_the_rest_later(client, books):
    _invoice(client, books["customer"], [_cost_line(books, 120)])
    cost = _unbilled(client, books["job"])["costs"][0]
    assert (cost["billed"], cost["unbilled"]) == (120, 180)
    # more than is left is refused, naming the cost and both figures
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "tax_rate": 0,
            "lines": [_cost_line(books, 180.01)],
        },
    )
    assert r.status_code == 409
    assert _detail(r) == "Bill SC-77 line 1 has 180.00 left to bill; 180.01 was asked."
    _invoice(client, books["customer"], [_cost_line(books, 180)])
    assert [c["source"] for c in _unbilled(client, books["job"])["costs"]] == [
        "expense"
    ]
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-12",
            "tax_rate": 0,
            "lines": [_cost_line(books, 1)],
        },
    )
    assert r.status_code == 409
    assert "already billed in full" in _detail(r)


def test_one_invoice_cannot_take_a_cost_twice_past_what_is_left(client, books):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "tax_rate": 0,
            "lines": [_cost_line(books, 200), _cost_line(books, 200)],
        },
    )
    assert r.status_code == 409
    assert "has 300.00 left to bill; 400.00 was asked" in _detail(r)
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 300


def test_an_expense_line_is_billed_and_one_line_can_carry_two_costs(client, books):
    inv = _invoice(
        client,
        books["customer"],
        [
            {
                "description": "Pass-through costs",
                "quantity": 1,
                "rate": 345.50,
                "billed_costs": [
                    {"bill_line_id": books["bill_line"], "amount": 300},
                    {"transaction_line_id": books["expense_line"], "amount": 45.5},
                ],
            }
        ],
    )
    assert len(inv["lines"][0]["billed_costs"]) == 2
    assert _unbilled(client, books["job"])["costs"] == []


@pytest.mark.parametrize(
    "link, fragment",
    [
        ({"amount": 10}, "exactly one cost"),
        ({"bill_line_id": 1, "transaction_line_id": 2, "amount": 10}, "exactly one"),
        ({"bill_line_id": 1, "amount": 0}, "more than 0"),
        ({"bill_line_id": 1, "amount": -5}, "more than 0"),
        ({"bill_line_id": 1, "amount": 1.005}, "two decimal places"),
        ({"bill_line_id": 1, "amount": 5, "markup_pct": -1}, "markup_pct"),
    ],
)
def test_a_link_that_cannot_be_is_refused_by_the_schema(client, books, link, fragment):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "lines": [
                {"description": "x", "quantity": 1, "rate": 5, "billed_costs": [link]}
            ],
        },
    )
    assert r.status_code == 422
    assert fragment in r.text


def test_costs_that_cannot_be_billed_here_are_refused_in_sentences(
    client, db_session, books
):
    def refused(lines, customer=None, **extra):
        r = client.post(
            "/api/invoices",
            json={
                "customer_id": customer or books["customer"],
                "date": "2026-11-11",
                "tax_rate": 0,
                "lines": lines,
                **extra,
            },
        )
        assert r.status_code in (400, 404, 409), r.text
        return r.status_code, _detail(r)

    def line(**link):
        return {"description": "x", "quantity": 1, "rate": 5, "billed_costs": [link]}

    # no such cost
    assert refused([line(bill_line_id=999999, amount=5)]) == (
        404,
        "There is no bill line 999999 to bill.",
    )
    status, said = refused([line(transaction_line_id=999999, amount=5)])
    assert status == 404 and "no expense line 999999" in said
    # the expense's bank line is a line of an expense, and not a cost
    bank_line = (
        db_session.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == books["expense"],
            TransactionLine.credit > 0,
        )
        .one()
    )
    status, said = refused([line(transaction_line_id=bank_line.id, amount=5)])
    assert status == 409 and "not marked billable" in said
    # a bill line not marked billable
    status, said = refused([line(bill_line_id=books["plain_line"], amount=5)])
    assert status == 409 and said.startswith("Bill SC-77 line 2 is not marked billable")
    # another customer's invoice
    other = _post(client, "/api/customers", {"name": "Another client"})
    status, said = refused(
        [line(bill_line_id=books["bill_line"], amount=5)], other["id"]
    )
    assert status == 400 and "belongs to a different customer" in said
    # a line on another job of the same customer
    second = _job(client, books["customer"], "Garage")
    status, said = refused(
        [{**line(bill_line_id=books["bill_line"], amount=5), "job_id": second["id"]}]
    )
    assert status == 400 and said.startswith("Line 1 bills Bill SC-77 line 1")
    # an invoice in another currency
    status, said = refused(
        [line(bill_line_id=books["bill_line"], amount=5)],
        currency="CAD",
        exchange_rate=1.35,
    )
    assert status == 400 and "company's own currency" in said
    # nothing was written by any of them
    assert db_session.query(InvoiceLineCost).count() == 0
    assert db_session.query(Invoice).count() == 0


def test_a_cost_on_no_job_is_not_offered_and_not_billed(client, books):
    bill = _bill(
        client,
        books["vendor"],
        [
            {
                "description": "No job",
                "account_id": books["account"],
                "quantity": 1,
                "rate": 20,
                "is_billable": True,
            }
        ],
        bill_number="SC-78",
    )
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "lines": [
                {
                    "description": "x",
                    "quantity": 1,
                    "rate": 20,
                    "billed_costs": [
                        {"bill_line_id": bill["lines"][0]["id"], "amount": 20}
                    ],
                }
            ],
        },
    )
    assert r.status_code == 409 and "is on no job" in _detail(r)


# ── the invoice changes ────────────────────────────────────────────────────


def _put(client, invoice_id, body, status=200):
    r = client.put(f"/api/invoices/{invoice_id}", json=body)
    assert r.status_code == status, r.text
    return r


def test_an_edit_that_sends_the_links_back_keeps_them(client, db_session, books):
    inv = _invoice(
        client,
        books["customer"],
        [_cost_line(books, 300), {"description": "Fee", "quantity": 1, "rate": 50}],
    )
    lines = [
        {
            k: ln[k]
            for k in ("description", "quantity", "rate", "job_id", "billed_costs")
        }
        for ln in inv["lines"]
    ]
    lines[1]["rate"] = 75
    got = _put(client, inv["id"], {"lines": lines}).json()
    assert got["total"] == "375.00"
    assert got["lines"][0]["billed_costs"][0]["amount"] == "300.00"
    assert db_session.query(InvoiceLineCost).count() == 1
    # the whole cost was this invoice's own, so it could be sent back whole
    assert [c["source"] for c in _unbilled(client, books["job"])["costs"]] == [
        "expense"
    ]
    # its own editor's reading counts what it bills as not billed
    mine = _unbilled(client, books["job"], invoice_id=inv["id"])["costs"]
    assert next(c for c in mine if c["source"] == "bill")["unbilled"] == 300
    # a header-only edit leaves the lines and their links alone
    _put(client, inv["id"], {"notes": "Thank you"})
    assert db_session.query(InvoiceLineCost).count() == 1


def test_an_edit_can_bill_less_or_drop_the_line_and_the_cost_comes_back(
    client, db_session, books
):
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    _put(client, inv["id"], {"lines": [_cost_line(books, 100)]})
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 200
    # the line gone (its billed_costs sent as an empty list on what is left)
    _put(
        client,
        inv["id"],
        {
            "lines": [
                {"description": "Fee", "quantity": 1, "rate": 50, "billed_costs": []}
            ]
        },
    )
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 300
    assert db_session.query(InvoiceLineCost).count() == 0
    # the old links left the audit log a DELETE each
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "invoice_line_costs", AuditLog.action == "DELETE"
        )
        .count()
        == 2
    )


def test_lines_resent_without_a_word_of_the_costs_are_refused_not_released(
    client, db_session, books
):
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    plain = [{"description": "Framing review", "quantity": 1, "rate": 300}]
    r = _put(client, inv["id"], {"lines": plain}, 409)
    assert r.json()["detail"]["code"] == "billed_costs_missing"
    assert "release_billed_costs: true" in r.json()["detail"]["message"]
    assert db_session.query(InvoiceLineCost).count() == 1
    # said to be meant, it lets them go
    _put(client, inv["id"], {"lines": plain, "release_billed_costs": True})
    assert db_session.query(InvoiceLineCost).count() == 0
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 300
    # an invoice that bills no cost is edited as it always was
    _put(client, inv["id"], {"lines": plain})


def test_an_invoice_that_bills_costs_stays_with_its_customer_and_currency(
    client, books
):
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    other = _post(client, "/api/customers", {"name": "Another client"})
    r = _put(client, inv["id"], {"customer_id": other["id"]}, 400)
    assert "job" in _detail(r).lower()
    r = _put(client, inv["id"], {"currency": "CAD", "exchange_rate": 1.3}, 400)
    assert "own currency" in _detail(r)


def test_voiding_the_invoice_lets_its_costs_go(client, db_session, books):
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    r = client.post(f"/api/invoices/{inv['id']}/void")
    assert r.status_code == 200, r.text
    assert db_session.query(InvoiceLineCost).count() == 0
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 300
    # and it can be billed again
    _invoice(client, books["customer"], [_cost_line(books, 300)])


def test_a_duplicate_of_the_invoice_bills_no_cost(client, db_session, books):
    inv = _invoice(client, books["customer"], [_cost_line(books, 300)])
    r = client.post(f"/api/invoices/{inv['id']}/duplicate")
    assert r.status_code in (200, 201), r.text
    assert r.json()["lines"][0]["billed_costs"] == []
    assert db_session.query(InvoiceLineCost).count() == 1


# ── a billed cost stays ────────────────────────────────────────────────────


def test_a_billed_bill_or_expense_cannot_be_voided(client, books):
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
    number = inv["invoice_number"]
    r = client.post(f"/api/bills/{books['bill']}/void")
    assert r.status_code == 409
    assert _detail(r) == (
        f"Line 1 of this bill is billed to the customer on invoice {number}. "
        "Take it off that invoice, or void the invoice, first."
    )
    r = client.post(f"/api/expenses/{books['expense']}/void")
    assert r.status_code == 409
    assert f"billed to the customer on invoice {number}" in _detail(r)
    # a change of the expense voids it first: refused the same way
    r = client.post(
        f"/api/expenses/{books['expense']}/replace",
        json={
            "date": "2026-11-04",
            "payee": "Print shop",
            "paid_from_account_id": books["bank"],
            "lines": [{"account_id": books["account"], "amount": 50}],
        },
    )
    assert r.status_code == 409 and "billed to the customer" in _detail(r)
    # the invoice voided, both go
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    assert client.post(f"/api/bills/{books['bill']}/void").status_code == 200
    assert client.post(f"/api/expenses/{books['expense']}/void").status_code == 200


def _bill_lines(client, bill_id):
    bill = client.get(f"/api/bills/{bill_id}").json()
    keep = (
        "id",
        "description",
        "account_id",
        "quantity",
        "rate",
        "job_id",
        "is_billable",
    )
    return [{k: ln[k] for k in keep} for ln in bill["lines"]]


def test_a_bill_edit_carries_the_links_to_the_rebuilt_lines(client, db_session, books):
    _invoice(client, books["customer"], [_cost_line(books, 120)])
    lines = _bill_lines(client, books["bill"])
    # the billed line moves to second place and grows; the edit keeps its link
    lines[0]["rate"] = 320
    r = client.put(f"/api/bills/{books['bill']}", json={"lines": lines[::-1]})
    assert r.status_code == 200, r.text
    new_id = next(
        ln["id"] for ln in r.json()["lines"] if ln["description"] == "Framing review"
    )
    link = db_session.query(InvoiceLineCost).one()
    assert link.bill_line_id == new_id and link.amount == D("120.00")
    cost = _unbilled(client, books["job"])["costs"][0]
    assert (cost["amount"], cost["billed"], cost["unbilled"]) == (320, 120, 200)
    assert cost["label"] == "Bill SC-77 line 2"
    # a header-only edit that re-posts (a new number) rebuilds the lines
    # from the stored ones, and carries the link again
    r = client.put(f"/api/bills/{books['bill']}", json={"bill_number": "SC-77A"})
    assert r.status_code == 200, r.text
    db_session.expire_all()
    link = db_session.query(InvoiceLineCost).one()
    again = next(
        ln["id"] for ln in r.json()["lines"] if ln["description"] == "Framing review"
    )
    assert link.bill_line_id == again
    assert _unbilled(client, books["job"])["costs"][0]["label"] == "Bill SC-77A line 2"


@pytest.mark.parametrize(
    "change, fragment",
    [
        ("drop", "so it cannot be removed"),
        ("unbillable", "so it stays billable"),
        ("job", "so it stays on its job"),
        ("shrink", "has 120.00 billed to the customer"),
    ],
)
def test_a_bill_edit_that_would_undo_a_billed_line_is_refused(
    client, db_session, books, change, fragment
):
    _invoice(client, books["customer"], [_cost_line(books, 120)])
    lines = _bill_lines(client, books["bill"])
    if change == "drop":
        lines = lines[1:]
    elif change == "unbillable":
        lines[0]["is_billable"] = False
    elif change == "job":
        lines[0]["job_id"] = _job(client, books["customer"], "Garage")["id"]
    else:
        lines[0]["rate"] = 119.99
    r = client.put(f"/api/bills/{books['bill']}", json={"lines": lines})
    assert r.status_code == 409, r.text
    assert fragment in _detail(r) and _detail(r).startswith("Line 1 of this bill")
    # nothing moved
    link = db_session.query(InvoiceLineCost).one()
    assert link.bill_line_id == books["bill_line"]
    assert _unbilled(client, books["job"])["costs"][0]["unbilled"] == 180


# ── who may ────────────────────────────────────────────────────────────────


def _bearer(client, role, label):
    """A client signed in by an API token of the role (the neighbouring
    tests' pattern: the token is the one /api/tokens hands back)."""
    from app.main import app

    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def test_a_read_only_sign_in_reads_the_costs_and_bills_none(client, db_session, books):
    reader = _bearer(client, "readonly", "reader")
    assert reader.get(f"/api/jobs/{books['job']}/unbilled-costs").status_code == 200
    assert reader.get("/api/reports/unbilled-job-costs").status_code == 200
    r = reader.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-11",
            "lines": [_cost_line(books, 300)],
        },
    )
    assert r.status_code == 403
    assert db_session.query(InvoiceLineCost).count() == 0


def test_billing_a_cost_into_a_closed_period_is_refused_as_any_invoice_is(
    client, db_session, books
):
    r = client.put("/api/settings", json={"closing_date": "2026-11-30"})
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "lines": [_cost_line(books, 300)],
        },
    )
    assert r.status_code == 403, r.text
    assert "closing date" in _detail(r)
    assert db_session.query(InvoiceLineCost).count() == 0
    # a cost from the closed period is billed on an invoice dated after it:
    # the link posts nothing into the closed period
    _invoice(client, books["customer"], [_cost_line(books, 300)], date="2026-12-02")
    assert db_session.query(InvoiceLineCost).count() == 1


# ── the report ─────────────────────────────────────────────────────────────


def test_the_report_groups_by_customer_and_job_with_totals(client, books):
    other = _post(client, "/api/customers", {"name": "Another client"})
    other_job = _job(client, other["id"], "Annex")
    _bill(
        client,
        books["vendor"],
        [
            {
                "description": "Survey",
                "account_id": books["account"],
                "quantity": 1,
                "rate": 60,
                "job_id": other_job["id"],
                "is_billable": True,
            }
        ],
        bill_number="SC-79",
        date="2026-12-01",
    )
    _invoice(client, books["customer"], [_cost_line(books, 100)])
    data = client.get("/api/reports/unbilled-job-costs").json()
    assert [j["job_name"] for j in data["jobs"]] == ["Annex", "Lakeside remodel"]
    assert data["count"] == 3
    assert (data["total_amount"], data["total_billed"], data["total_unbilled"]) == (
        405.5,
        100,
        305.5,
    )
    lakeside = data["jobs"][1]
    assert lakeside["customer_name"] == "Test Customer"
    assert (lakeside["amount"], lakeside["billed"], lakeside["unbilled"]) == (
        345.5,
        100,
        245.5,
    )
    # one customer's, one job's
    mine = client.get(
        f"/api/reports/unbilled-job-costs?customer_id={books['customer']}"
    ).json()
    assert [j["job_id"] for j in mine["jobs"]] == [books["job"]]
    one = client.get(f"/api/reports/unbilled-job-costs?job_id={other_job['id']}").json()
    assert one["total_unbilled"] == 60
    # as of a day: costs and billings dated on or before it
    early = client.get("/api/reports/unbilled-job-costs?as_of=2026-11-05").json()
    assert early["as_of"] == "2026-11-05"
    assert (early["total_amount"], early["total_billed"]) == (345.5, 0)
    assert client.get("/api/reports/unbilled-job-costs?asof=x").status_code == 422


def test_the_report_downloads_as_csv_and_prints(client, books):
    r = client.get("/api/reports/unbilled-job-costs/csv")
    assert r.status_code == 200
    text = r.text
    assert "Unbilled Job Costs" in text and "All dates" in text
    assert (
        "Test Customer,Lakeside remodel,2026-11-03,Structural consultant,Bill SC-77"
        in text
    )
    assert "Grand total" in text and "345.50" in text
    r = client.get("/api/reports/unbilled-job-costs/print?as_of=2026-12-31")
    assert r.status_code == 200
    assert "Unbilled Job Costs" in r.text and "As of 2026-12-31" in r.text
    assert "Framing review" in r.text


def test_the_report_saves_as_a_pdf(client, books):
    """Its own test: it renders through WeasyPrint, and skips where the
    native stack is not installed (the Windows CI image)."""
    r = client.get("/api/reports/unbilled-job-costs/pdf")
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content[:4] == b"%PDF"
    assert "unbilled-job-costs_all.pdf" in r.headers["content-disposition"]


# ── Unbilled on Job Profitability ──────────────────────────────────────────


def _profitability(client, start, end, **params):
    r = client.get(
        "/api/reports/job-profitability",
        params={"start_date": start, "end_date": end, **params},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_job_profitability_shows_each_jobs_unbilled_as_of_its_end_date(client, books):
    """The Unbilled column is Unbilled Job Costs as of the report's end
    date, job by job and in total. A cost dated before the start date that
    is still waiting counts, and its job gets a row for that alone."""
    other = _post(client, "/api/customers", {"name": "Another client"})
    other_job = _job(client, other["id"], "Annex")
    _bill(
        client,
        books["vendor"],
        [
            {
                "description": "Survey",
                "account_id": books["account"],
                "quantity": 1,
                "rate": 60,
                "job_id": other_job["id"],
                "is_billable": True,
            }
        ],
        bill_number="SC-79",
        date="2026-10-01",
    )
    # untagged activity: the "No job" row, which has no unbilled figure
    _expense(
        client,
        books,
        [{"account_id": books["account"], "amount": 12, "description": "Coffee"}],
    )
    _invoice(client, books["customer"], [_cost_line(books, 100)])

    data = _profitability(client, "2026-11-01", "2026-11-30")
    rows = {r["job_name"]: r for r in data["jobs"]}
    assert rows["Lakeside remodel"]["unbilled"] == 245.5
    annex = rows["Annex"]
    assert annex["unbilled"] == 60
    assert (annex["income"], annex["total_costs"], annex["net_income"]) == (0, 0, 0)
    assert annex["customer_name"] == "Another client"
    no_job = next(r for r in data["jobs"] if r["job_id"] is None)
    assert no_job["unbilled"] is None
    # the same figures as Unbilled Job Costs on the end date
    report = client.get("/api/reports/unbilled-job-costs?as_of=2026-11-30").json()
    assert data["total_unbilled"] == report["total_unbilled"] == 305.5
    for job in report["jobs"]:
        assert rows[job["job_name"]]["unbilled"] == job["unbilled"]
    # the income, cost and net totals are the period's, untouched
    assert data["total_costs"] == sum(r["total_costs"] for r in data["jobs"])

    # before the invoice's date the cost is still waiting in full
    early = _profitability(client, "2026-11-01", "2026-11-05")
    assert {r["job_name"]: r["unbilled"] for r in early["jobs"]}[
        "Lakeside remodel"
    ] == 345.5
    assert early["total_unbilled"] == 405.5
    # one customer's jobs: that customer's unbilled only
    mine = _profitability(
        client, "2026-11-01", "2026-11-30", customer_id=books["customer"]
    )
    assert [r["job_name"] for r in mine["jobs"]] == ["Lakeside remodel"]
    assert mine["total_unbilled"] == 245.5
    # a later period with no activity still carries what waits
    later = _profitability(client, "2026-12-01", "2026-12-31")
    assert later["total_unbilled"] == 305.5


def test_job_profitability_csv_and_print_carry_the_unbilled_column(client, books):
    _invoice(client, books["customer"], [_cost_line(books, 100)])
    qs = "start_date=2026-11-01&end_date=2026-11-30"
    csv = client.get(f"/api/reports/job-profitability/csv?{qs}")
    assert csv.status_code == 200, csv.text
    lines = csv.text.splitlines()
    assert "Unbilled as of 2026-11-30" in csv.text
    header = next(ln for ln in lines if ln.startswith("Customer,Job,"))
    assert header.endswith(",Margin,Unbilled")
    lakeside = next(ln for ln in lines if ",Lakeside remodel," in ln)
    assert lakeside.endswith(",245.50")
    total = next(ln for ln in lines if ln.startswith("Total,"))
    assert total.endswith(",,245.50")
    page = client.get(f"/api/reports/job-profitability/print?{qs}")
    assert page.status_code == 200, page.text
    assert "Unbilled" in page.text and "Unbilled as of 2026-11-30" in page.text
    assert "$245.50" in page.text


# ── settings ───────────────────────────────────────────────────────────────


def test_the_settings_take_an_item_and_a_markup_and_refuse_what_cannot_be(
    client, books
):
    s = client.get("/api/settings").json()
    assert (
        s["job_cost_item_id"],
        s["job_cost_markup_item_id"],
        s["job_cost_markup_pct"],
    ) == ("", "", "")
    item = _post(
        client,
        "/api/items",
        {"name": "Billed job costs", "item_type": "service", "rate": 0},
    )
    r = client.put(
        "/api/settings",
        json={"job_cost_item_id": str(item["id"]), "job_cost_markup_pct": "12.5"},
    )
    assert r.status_code == 200, r.text
    s = client.get("/api/settings").json()
    assert (s["job_cost_item_id"], s["job_cost_markup_pct"]) == (
        str(item["id"]),
        "12.5",
    )
    for body, fragment in (
        ({"job_cost_item_id": "999999"}, "Item for billed job costs must be"),
        ({"job_cost_markup_item_id": "abc"}, "Item for markup must be"),
        ({"job_cost_markup_pct": "1000"}, "Default markup on job costs must be"),
        ({"job_cost_markup_pct": "-1"}, "Default markup on job costs must be"),
    ):
        r = client.put("/api/settings", json=body)
        assert r.status_code == 422, r.text
        assert fragment in r.text
    r = client.put("/api/settings", json={"job_cost_item_id": ""})
    assert r.status_code == 200
    assert client.get("/api/settings").json()["job_cost_item_id"] == ""


# ── the schema and the migration ───────────────────────────────────────────


def test_the_api_reference_describes_it(client):
    spec = client.get("/openapi.json").json()
    schemas = spec["components"]["schemas"]
    assert "billed_costs" in schemas["InvoiceLineCreate"]["properties"]
    assert "billed_costs" in schemas["InvoiceLineResponse"]["properties"]
    assert "release_billed_costs" in schemas["InvoiceUpdate"]["properties"]
    assert set(schemas["BilledCostIn"]["properties"]) == {
        "bill_line_id",
        "transaction_line_id",
        "amount",
        "markup_pct",
    }
    for path in (
        "/api/jobs/{job_id}/unbilled-costs",
        "/api/reports/unbilled-job-costs",
        "/api/reports/unbilled-job-costs/pdf",
        "/api/reports/unbilled-job-costs/csv",
        "/api/reports/unbilled-job-costs/print",
    ):
        assert "get" in spec["paths"][path], path


def test_the_migration_makes_the_table_and_takes_it_away(tmp_path):
    import sqlite3
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    root = Path(__file__).resolve().parents[1]
    db = tmp_path / "costs.db"
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    assert script.get_revision("c1206a3f5d7b").down_revision == "c1090b5d7f9a"
    command.upgrade(cfg, "c1090b5d7f9a")
    command.upgrade(cfg, "c1206a3f5d7b")  # its own step (#770)
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(invoice_line_costs)")}
        assert cols == {
            "id",
            "invoice_id",
            "invoice_line_id",
            "bill_line_id",
            "transaction_line_id",
            "amount",
            "markup_pct",
            "created_at",
        }
        # exactly one cost, and an amount above zero
        for bad in (
            "(1, 1, NULL, NULL, 5)",
            "(1, 1, 1, 1, 5)",
            "(1, 1, 1, NULL, 0)",
        ):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO invoice_line_costs (invoice_id, invoice_line_id,"
                    f" bill_line_id, transaction_line_id, amount) VALUES {bad}"
                )
        # the columns reserved in f0a1b2c3d4e5 stay as they are
        for table in ("bill_lines", "transaction_lines"):
            names = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            assert "billed_invoice_line_id" in names
    command.upgrade(cfg, "c1206a3f5d7b")  # a second run changes nothing
    command.downgrade(cfg, "c1090b5d7f9a")
    with sqlite3.connect(db) as conn:
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "invoice_line_costs" not in tables


# ── Activity, the job page, Reclassify ─────────────────────────────────────


def _age(db):
    """Move every audit row written so far back in time, so the next save's
    rows are another save's by a clear margin (SQLite stamps to the second)."""
    from datetime import timedelta

    for row in db.query(AuditLog).all():
        if row.timestamp is not None:
            row.timestamp = row.timestamp - timedelta(minutes=1)
    db.commit()


def _said(client, invoice_id):
    """What each save said of job costs, the newest save first."""
    r = client.get(f"/api/activity?type=invoice&id={invoice_id}")
    assert r.status_code == 200, r.text
    per_event = [
        [d for d in e["details"] if "ob cost" in d] for e in r.json()["events"]
    ]
    return [said for said in per_event if said]


def test_the_invoices_activity_says_what_it_bills_and_what_it_lets_go(
    client, db_session, books
):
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
    made = [
        "Job cost billed: Bill SC-77 line 1, $300.00",
        "Job cost billed: Expense 1042 of 2026-11-04, $45.50",
    ]
    assert _said(client, inv["id"]) == [made]
    # an edit that keeps a link says nothing of it; one that lets a cost go
    # says which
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
    dropped = ["Job cost no longer billed: Expense 1042 of 2026-11-04, $45.50"]
    assert _said(client, inv["id"]) == [dropped, made]
    # a bill's edit moves the link to the rebuilt line: no event of the invoice's
    _age(db_session)
    r = client.put(
        f"/api/bills/{books['bill']}",
        json={"lines": _bill_lines(client, books["bill"])},
    )
    assert r.status_code == 200, r.text
    assert _said(client, inv["id"]) == [dropped, made]
    _age(db_session)
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    assert _said(client, inv["id"]) == [
        ["Job cost no longer billed: Bill SC-77 line 1, $300.00"],
        dropped,
        made,
    ]


def _tree_lines(client, job_id):
    tree = client.get(f"/api/jobs/{job_id}/cost-tree").json()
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

    walk(tree)
    return {ln["description"]: ln for ln in found}


def test_the_job_page_marks_a_cost_billed_or_part_billed(client, books):
    lines = _tree_lines(client, books["job"])
    assert lines["Framing review"]["billed"] is None
    inv = _invoice(
        client,
        books["customer"],
        [
            _cost_line(books, 120),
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
    lines = _tree_lines(client, books["job"])
    where = f"invoice {inv['invoice_number']}"
    assert (
        lines["Framing review"]["billed"],
        lines["Framing review"]["billed_on"],
    ) == (
        "part",
        where,
    )
    assert (lines["Plan prints"]["billed"], lines["Plan prints"]["billed_on"]) == (
        "billed",
        where,
    )
    # the bill's line that is not billable has no reading
    assert lines["Office copy"]["billed"] is None


def test_reclassify_leaves_a_billed_cost_on_its_job(client, db_session, books):
    from app.services import job_cost_billing

    line = db_session.get(TransactionLine, books["expense_line"])
    txn = db_session.get(Transaction, line.transaction_id)
    assert job_cost_billing.line_is_billed(db_session, line, txn) is False
    _invoice(
        client,
        books["customer"],
        [
            {
                "description": "Prints",
                "quantity": 1,
                "rate": 45.5,
                "billed_costs": [
                    {"transaction_line_id": books["expense_line"], "amount": 45.5}
                ],
            },
            _cost_line(books, 10),
        ],
    )
    assert job_cost_billing.line_is_billed(db_session, line, txn) is True
    # a bill's ledger line is billed when a line of its bill is
    from app.models.bills import Bill

    bill = db_session.get(Bill, books["bill"])
    posted = (
        db_session.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == bill.transaction_id,
            TransactionLine.debit > 0,
        )
        .first()
    )
    assert job_cost_billing.line_is_billed(
        db_session, posted, db_session.get(Transaction, bill.transaction_id)
    )


# ── a bill's tax, stock items and the bill's currency (review of #1333) ────


def _billable(books, description, rate, quantity=1, **extra):
    return {
        "description": description,
        "account_id": books["account"],
        "quantity": quantity,
        "rate": rate,
        "job_id": books["job"],
        "is_billable": True,
        **extra,
    }


def test_a_taxed_bills_cost_is_what_the_bill_posted_tax_share_included(
    client, db_session, books
):
    """Tax on a purchase is part of what the lines cost: the job's ledger
    carries 110.00 for a 100.00 line of a bill taxed 10%, and that is the
    cost offered, billed 'in full' and marked billed on the job page."""
    job = _job(client, books["customer"], "Garage")
    books = {**books, "job": job["id"]}
    bill = _bill(
        client,
        books["vendor"],
        [
            _billable(books, "Taxed lumber delivery", 100),
            {**_billable(books, "Taxed office share", 50), "is_billable": False},
        ],
        bill_number="TX-1",
        tax_rate=0.1,
    )
    assert D(str(bill["total"])) == D("165.00")
    line_id = bill["lines"][0]["id"]
    posted = (
        db_session.query(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == "bill",
            Transaction.source_id == bill["id"],
            TransactionLine.is_billable.is_(True),
        )
        .one()
    )
    assert posted.debit == D("110.00")
    got = _unbilled(client, job["id"])
    cost = got["costs"][0]
    assert (cost["amount"], cost["unbilled"]) == (110, 110)
    assert D(str(got["total_unbilled"])) == D("110.00")
    report = client.get(f"/api/reports/unbilled-job-costs?job_id={job['id']}").json()
    assert D(str(report["total_unbilled"])) == D("110.00")

    def line(amount):
        return {
            "description": "Lumber delivery",
            "quantity": 1,
            "rate": amount,
            "billed_costs": [{"bill_line_id": line_id, "amount": amount}],
        }

    r = _invoice(client, books["customer"], [line(110.01)], 409)
    assert "has 110.00 left to bill" in r["detail"]
    # 100.00 is part of it; the 10.00 of tax is still waiting
    first = _invoice(client, books["customer"], [line(100)])
    assert _unbilled(client, job["id"])["costs"][0]["unbilled"] == 10
    assert _tree_lines(client, job["id"])["Taxed lumber delivery"]["billed"] == "part"
    _put(client, first["id"], {"lines": [line(110)]})
    assert _unbilled(client, job["id"])["costs"] == []
    assert _tree_lines(client, job["id"])["Taxed lumber delivery"]["billed"] == "billed"
    # the bill's tax cannot be taken off under what is billed
    r = client.put(f"/api/bills/{bill['id']}", json={"tax_rate": 0})
    assert r.status_code == 409, r.text
    assert "has 110.00 billed to the customer" in _detail(r)
    assert db_session.query(InvoiceLineCost).one().amount == D("110.00")


def _stock_item(client, seed_accounts, name="Framing lumber"):
    return _post(
        client,
        "/api/items",
        {
            "name": name,
            "item_type": "product",
            "rate": "6.00",
            "cost": "4.00",
            "track_inventory": True,
            "asset_account_id": seed_accounts["1300"].id,
        },
    )


def test_a_bill_line_that_bought_stock_is_not_a_job_cost_to_bill(
    client, db_session, seed_accounts, books
):
    """Its debit went to Inventory. Billed at quantity 1 on its own item it
    would sell one unit and leave the rest in stock, so it is not offered,
    and a line that bills any cost is refused a stock item."""
    from app.models.items import Item

    item = _stock_item(client, seed_accounts)
    bill = _bill(
        client,
        books["vendor"],
        [_billable(books, "Studs", 4, quantity=50, item_id=item["id"])],
        bill_number="LB-9",
    )
    stock_line = bill["lines"][0]["id"]
    for params in ({}, {"include_billed": "true"}):
        listed = {
            c["bill_line_id"]
            for c in _unbilled(client, books["job"], **params)["costs"]
        }
        assert stock_line not in listed and books["bill_line"] in listed
    report = client.get(f"/api/reports/unbilled-job-costs?job_id={books['job']}").json()
    assert D(str(report["total_unbilled"])) == D("345.50")
    # asked for by its id all the same: refused, on any item
    r = _invoice(
        client,
        books["customer"],
        [
            {
                "description": "Studs",
                "quantity": 1,
                "rate": 200,
                "billed_costs": [{"bill_line_id": stock_line, "amount": 200}],
            }
        ],
        409,
    )
    assert "Bill LB-9 line 1 bought the stock item Framing lumber" in r["detail"]
    # a real cost on a stock item is refused too
    r = _invoice(
        client, books["customer"], [_cost_line(books, 300, item_id=item["id"])], 400
    )
    assert r["detail"].startswith(
        "Line 1 bills a job cost on the stock item Framing lumber"
    )
    assert db_session.query(InvoiceLineCost).count() == 0
    assert db_session.get(Item, item["id"]).quantity_on_hand == 50
    # a billed line cannot be moved onto a stock item by the bill's edit
    _invoice(client, books["customer"], [_cost_line(books, 120)])
    lines = _bill_lines(client, books["bill"])
    lines[0]["item_id"] = item["id"]
    r = client.put(f"/api/bills/{books['bill']}", json={"lines": lines})
    assert r.status_code == 409, r.text
    assert "so it cannot be put on the stock item Framing lumber" in _detail(r)
    # and neither setting takes a stock item
    for key in ("job_cost_item_id", "job_cost_markup_item_id"):
        r = client.put("/api/settings", json={key: str(item["id"])})
        assert r.status_code == 422, r.text
        assert "cannot be a stock item" in r.text


def test_a_bill_with_a_billed_line_stays_in_the_companys_currency(
    client, db_session, books
):
    inv = _invoice(client, books["customer"], [_cost_line(books, 100)])
    r = client.put(
        f"/api/bills/{books['bill']}", json={"currency": "CAD", "exchange_rate": 1.3}
    )
    assert r.status_code == 409, r.text
    said = _detail(r)
    assert said.startswith("Line 1 of this bill is billed to the customer on invoice")
    assert inv["invoice_number"] in said and "so the bill stays in USD" in said
    # nothing moved: the cost is still listed, and its invoice still saves
    assert client.get(f"/api/bills/{books['bill']}").json()["currency"] == "USD"
    cost = _unbilled(client, books["job"], include_billed="true")["costs"][0]
    assert (cost["billed"], cost["unbilled"]) == (100, 200)
    _put(client, inv["id"], {"lines": [_cost_line(books, 100)]})
    # with the cost let go, the bill's currency is the user's to change
    assert client.post(f"/api/invoices/{inv['id']}/void").status_code == 200
    r = client.put(
        f"/api/bills/{books['bill']}", json={"currency": "CAD", "exchange_rate": 1.3}
    )
    assert r.status_code == 200, r.text
    assert db_session.query(InvoiceLineCost).count() == 0
