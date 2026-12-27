"""Cost categories (#1206): the costs billed to a customer grouped by kind,
each kind with its own markup and its own way of posting.

A category is off until a company turns it on; with none on, nothing on an
invoice, in the ledger or on the printed page is different. An invoice line
in one keeps its heading and the accounts it posts to from the day it was
saved.
"""

import re
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.models.accounts import Account
from app.models.cost_categories import CostCategory
from app.models.invoices import Invoice, InvoiceLine, InvoiceLineCost
from app.models.items import Item
from app.models.transactions import TransactionLine

pytestmark = pytest.mark.usefixtures("cash_reading_agrees")

D = Decimal
API = "/api/cost-categories"
JAN, DEC = "2026-01-01", "2026-12-31"


def _post(client, url, body, status=201):
    r = client.post(url, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _put(client, url, body, status=200):
    r = client.put(url, json=body)
    assert r.status_code == status, r.text
    return r.json()


def _get(client, url, **params):
    r = client.get(url, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _detail(r):
    d = r.json()["detail"]
    return d["message"] if isinstance(d, dict) else d


def _category(client, name="Outside consultants", **fields):
    return _post(client, API, {"name": name, **fields})


@pytest.fixture
def books(client, seed_accounts, seed_customer):
    """A job with three costs to bill: a consultant's 300.00 and prints of
    80.00 on one bill, to two accounts, and an expense of 45.50."""
    vendor = _post(client, "/api/vendors", {"name": "Structural consultant"})
    job = _post(
        client,
        "/api/jobs",
        {"customer_id": seed_customer.id, "name": "Lakeside remodel"},
    )
    account = {
        name: _post(
            client,
            "/api/accounts",
            {"name": name, "account_number": number, "account_type": kind},
        )["id"]
        for name, number, kind in (
            ("Project consultants", "6871", "expense"),
            ("Project prints", "6872", "expense"),
            ("Markup earned", "4871", "income"),
            ("Costs billed", "4872", "income"),
        )
    }

    def cost(description, name, rate):
        return {
            "description": description,
            "account_id": account[name],
            "quantity": 1,
            "rate": rate,
            "job_id": job["id"],
            "is_billable": True,
        }

    bill = _post(
        client,
        "/api/bills",
        {
            "vendor_id": vendor["id"],
            "date": "2026-11-03",
            "bill_number": "SC-77",
            "lines": [
                cost("Framing review", "Project consultants", 300),
                cost("Plan prints", "Project prints", 80),
            ],
        },
    )
    expense = _post(
        client,
        "/api/expenses",
        {
            "date": "2026-11-04",
            "payee": "Print shop",
            "paid_from_account_id": seed_accounts["1000"].id,
            "lines": [
                {
                    "account_id": account["Project prints"],
                    "amount": 45.50,
                    "description": "Large prints",
                    "job_id": job["id"],
                    "is_billable": True,
                }
            ],
        },
    )
    fee = _post(
        client, "/api/items", {"name": "Design fee", "item_type": "service", "rate": 1}
    )
    return {
        "customer": seed_customer.id,
        "vendor": vendor["id"],
        "job": job["id"],
        "bill": bill["id"],
        "bill_body": bill,
        "review": bill["lines"][0]["id"],
        "prints": bill["lines"][1]["id"],
        "expense": expense,
        "fee": fee["id"],
        "bank": seed_accounts["1000"].id,
        "income": seed_accounts["4000"].id,
        **account,
    }


def _cost(line_id, amount, rate=None, **fields):
    return {
        "description": "Framing review",
        "quantity": 1,
        "rate": amount if rate is None else rate,
        "billed_costs": [{"bill_line_id": line_id, "amount": amount}],
        **fields,
    }


def _invoice(client, books, lines, status=201, **extra):
    return _post(
        client,
        "/api/invoices",
        {
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "tax_rate": 0,
            "lines": lines,
            **extra,
        },
        status,
    )


def _credits(db, invoice_id):
    """What the invoice's entry credits, by account name: {name: amount}."""
    db.expire_all()
    invoice = db.get(Invoice, invoice_id)
    out: dict[str, Decimal] = {}
    total = D(0)
    for line, name in (
        db.query(TransactionLine, Account.name)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(TransactionLine.transaction_id == invoice.transaction_id)
    ):
        total += D(line.debit or 0) - D(line.credit or 0)
        if line.credit:
            out[name] = out.get(name, D(0)) + D(line.credit)
    assert total == 0
    return out


def _balances(client, basis):
    """The Profit and Loss by account name on a basis."""
    data = _get(
        client,
        "/api/reports/profit-loss",
        start_date=JAN,
        end_date=DEC,
        basis=basis,
    )
    return {
        row["account_name"]: D(str(row["amount"]))
        for section in ("income", "cogs", "expenses")
        for row in data[section]
        if D(str(row["amount"])) != 0
    }


# ── the list ───────────────────────────────────────────────────────────────


def test_the_list_is_kept_and_ordered(client):
    assert _get(client, API) == []
    first = _category(client, "Outside consultants", markup_pct="10")
    second = _category(client, "Prints")
    assert (first["sort_order"], second["sort_order"]) == (1, 2)
    assert D(first["markup_pct"]) == 10
    assert first["markup_own_line"] is True and first["posting"] == "item"
    assert first["in_use"] is False
    _put(client, f"{API}/{second['id']}", {"sort_order": 0, "is_active": True})
    assert [c["name"] for c in _get(client, API)] == ["Prints", "Outside consultants"]
    _put(client, f"{API}/{second['id']}", {"is_active": False})
    assert [c["name"] for c in _get(client, API)] == ["Outside consultants"]
    assert len(_get(client, API, include_inactive=True)) == 2
    assert client.delete(f"{API}/{second['id']}").status_code == 200
    assert len(_get(client, API, include_inactive=True)) == 1
    assert client.delete(f"{API}/{second['id']}").status_code == 404


@pytest.mark.parametrize(
    "body, status, says",
    [
        ({"name": "  "}, 422, ""),
        ({"name": "OUTSIDE consultants"}, 409, "already a cost category"),
        ({"name": "A", "markup_pct": -1}, 422, "percent from 0"),
        ({"name": "A", "markup_pct": 1000}, 422, "percent from 0"),
        ({"name": "A", "markup_pct": "1.23456"}, 422, "four decimal places"),
        ({"name": "A", "posting": "somewhere"}, 422, ""),
        ({"name": "A", "posting": "income_account"}, 400, "Choose the income account"),
        ({"name": "A", "markup_account_id": 999999}, 404, "not found"),
    ],
)
def test_a_category_that_cannot_be_is_refused(client, body, status, says):
    _category(client)
    r = client.post(API, json=body)
    assert r.status_code == status, r.text
    assert says in r.text


def test_markup_and_costs_post_to_income_accounts_only(client, books):
    for field in ("markup_account_id", "income_account_id"):
        r = client.post(API, json={"name": "A", field: books["Project prints"]})
        assert r.status_code == 400
        assert "not an active income account" in _detail(r)
    row = _category(
        client, posting="income_account", income_account_id=books["Costs billed"]
    )
    r = client.put(f"{API}/{row['id']}", json={"income_account_id": None})
    assert r.status_code == 400


def _bearer(client, role):
    r = client.post("/api/tokens", json={"label": f"{role} token", "role": role})
    assert r.status_code in (200, 201), r.text
    c = TestClient(client.app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


@pytest.mark.parametrize("role", ["readonly", "bookkeeper"])
def test_only_an_administrator_changes_the_list(client, role):
    row = _category(client)
    other = _bearer(client, role)
    assert other.get(API).status_code == 200
    assert other.post(API, json={"name": "B"}).status_code == 403
    assert other.put(f"{API}/{row['id']}", json={"name": "B"}).status_code == 403
    assert other.delete(f"{API}/{row['id']}").status_code == 403
    assert [c["name"] for c in _get(client, API)] == [row["name"]]


def test_a_category_in_use_is_kept(client, books):
    row = _category(client)
    _put(client, f"/api/items/{books['fee']}", {"cost_category_id": row["id"]})
    assert _get(client, API)[0]["in_use"] is True
    r = client.delete(f"{API}/{row['id']}")
    assert r.status_code == 409 and "Make it inactive" in _detail(r)
    _put(client, f"/api/items/{books['fee']}", {"cost_category_id": None})
    assert client.delete(f"{API}/{row['id']}").status_code == 200


def test_an_account_a_category_posts_to_is_not_deleted(client, books):
    _category(client, markup_account_id=books["Markup earned"])
    r = client.delete(f"/api/accounts/{books['Markup earned']}")
    assert r.status_code in (400, 409), r.text


# ── where a cost gets its category ─────────────────────────────────────────


def test_a_cost_starts_in_its_accounts_or_its_items_category(client, books):
    consultants = _category(client, "Outside consultants")
    prints = _category(client, "Prints")
    _put(
        client,
        f"/api/accounts/{books['Project consultants']}",
        {"cost_category_id": consultants["id"]},
    )
    costs = _get(client, f"/api/jobs/{books['job']}/unbilled-costs")["costs"]
    assert [c["cost_category_id"] for c in costs] == [consultants["id"], None, None]
    # an item on the bill's line says so before its account does
    _put(client, f"/api/items/{books['fee']}", {"cost_category_id": prints["id"]})
    body = {
        "lines": [
            {
                "id": ln["id"],
                "description": ln["description"],
                "account_id": ln["account_id"],
                "item_id": books["fee"] if n == 0 else None,
                "quantity": 1,
                "rate": ln["rate"],
                "job_id": books["job"],
                "is_billable": True,
            }
            for n, ln in enumerate(books["bill_body"]["lines"])
        ]
    }
    _put(client, f"/api/bills/{books['bill']}", body)
    costs = _get(client, f"/api/jobs/{books['job']}/unbilled-costs")["costs"]
    assert [c["cost_category_id"] for c in costs] == [prints["id"], None, None]
    # one no longer in use starts nothing
    _put(client, f"{API}/{prints['id']}", {"is_active": False})
    costs = _get(client, f"/api/jobs/{books['job']}/unbilled-costs")["costs"]
    assert costs[0]["cost_category_id"] == consultants["id"]


def test_the_pickers_costs_come_grouped(client, books):
    url = "/api/reports/unbilled-job-costs"
    assert _get(client, url)["categories"] == []
    consultants = _category(client, "Outside consultants")
    prints = _category(client, "Prints", sort_order=0)
    for account, category in (
        ("Project consultants", consultants),
        ("Project prints", prints),
    ):
        _put(
            client,
            f"/api/accounts/{books[account]}",
            {"cost_category_id": category["id"]},
        )
    data = _get(client, url)
    assert [(g["name"], g["count"], D(g["unbilled"])) for g in data["categories"]] == [
        ("Prints", 2, D("125.50")),
        ("Outside consultants", 1, D("300.00")),
    ]
    assert data["categories"][1]["costs"] == [
        {"bill_line_id": books["review"], "transaction_line_id": None}
    ]
    _put(client, f"/api/accounts/{books['Project prints']}", {"cost_category_id": None})
    groups = _get(client, url)["categories"]
    assert [g["name"] for g in groups] == [None, "Outside consultants"]


def test_a_category_goes_on_an_expense_account_and_must_be_in_use(client, books):
    row = _category(client)
    url = f"/api/accounts/{books['Markup earned']}"
    r = client.put(url, json={"cost_category_id": row["id"]})
    assert r.status_code == 400 and "expense or cost of goods" in _detail(r)
    _put(client, f"{API}/{row['id']}", {"is_active": False})
    for url in (
        f"/api/accounts/{books['Project prints']}",
        f"/api/items/{books['fee']}",
    ):
        r = client.put(url, json={"cost_category_id": row["id"]})
        assert r.status_code == 400 and "not in use" in _detail(r)
        assert client.put(url, json={"cost_category_id": 9999}).status_code == 404


def test_a_typed_line_takes_its_items_category_unless_told(client, books):
    row = _category(client)
    _put(client, f"/api/items/{books['fee']}", {"cost_category_id": row["id"]})
    typed = {"item_id": books["fee"], "description": "Mileage", "rate": 20}
    lines = _invoice(client, books, [typed, {**typed, "cost_category_id": None}])[
        "lines"
    ]
    assert [ln["cost_category_name"] for ln in lines] == ["Outside consultants", None]


# ── posting ────────────────────────────────────────────────────────────────

# what the category says, where the markup is, and the credits of a 300.00
# cost billed at 10%
POSTINGS = {
    "as its item posts": ({}, {"Service Income": 330}),
    "markup to its own account": (
        {"markup_account_id": "Markup earned"},
        {"Service Income": 300, "Markup earned": 30},
    ),
    "back to the cost's account": (
        {"posting": "cost_account", "markup_account_id": "Markup earned"},
        {"Project consultants": 300, "Markup earned": 30},
    ),
    "back, with no markup account": (
        {"posting": "cost_account"},
        {"Project consultants": 300, "Service Income": 30},
    ),
    "to an income account": (
        {"posting": "income_account", "income_account_id": "Costs billed"},
        {"Costs billed": 330},
    ),
    "to an income account, markup apart": (
        {
            "posting": "income_account",
            "income_account_id": "Costs billed",
            "markup_account_id": "Markup earned",
        },
        {"Costs billed": 300, "Markup earned": 30},
    ),
}


@pytest.mark.parametrize("own_line", [True, False], ids=["own line", "folded in"])
@pytest.mark.parametrize("case", list(POSTINGS))
def test_where_a_cost_and_its_markup_post(client, db_session, books, case, own_line):
    says, credits = POSTINGS[case]
    row = _category(
        client,
        **{k: books[v] if k.endswith("_account_id") else v for k, v in says.items()},
    )
    if own_line:
        lines = [
            _cost(books["review"], 300, cost_category_id=row["id"]),
            {
                "description": "Markup 10%",
                "rate": 30,
                "cost_category_id": row["id"],
                "is_category_markup": True,
            },
        ]
    else:
        lines = [_cost(books["review"], 300, 330, cost_category_id=row["id"])]
    invoice = _invoice(client, books, lines)
    assert D(invoice["total"]) == 330
    got = _credits(db_session, invoice["id"])
    names = {books["income"]: "Service Income"}
    income = db_session.get(Account, books["income"]).name
    want = {income if k == names[books["income"]] else k: v for k, v in credits.items()}
    assert got == want

    # unpaid: earned on the accrual basis, nothing on the cash basis
    accrual = _balances(client, "accrual")
    net = D(300) - D(want.get("Project consultants", 0))
    assert accrual.get("Project consultants", D(0)) == net
    assert "Project consultants" not in _balances(client, "cash")
    assert "Markup earned" not in _balances(client, "cash")

    # half paid: half of each on the cash basis; then all of it
    for paid, part in ((165, D("0.5")), (165, D(1))):
        _post(
            client,
            "/api/payments",
            {
                "customer_id": books["customer"],
                "date": "2026-11-20",
                "amount": paid,
                "deposit_to_account_id": books["bank"],
                "allocations": [{"invoice_id": invoice["id"], "amount": paid}],
            },
        )
        cash = _balances(client, "cash")
        for name, amount in want.items():
            sign = -1 if name == "Project consultants" else 1
            assert cash[name] == sign * amount * part, (name, cash)
    assert _balances(client, "accrual") == accrual

    # the bill paid too: the cost and what it posted back net out
    _post(
        client,
        "/api/bill-payments",
        {
            "vendor_id": books["vendor"],
            "date": "2026-11-21",
            "amount": 380,
            "pay_from_account_id": books["bank"],
            "allocations": [{"bill_id": books["bill"], "amount": 380}],
        },
    )
    assert _balances(client, "cash").get("Project consultants", D(0)) == net


def test_a_typed_line_has_no_cost_to_post_back_to(client, db_session, books):
    back = _category(client, "Back", posting="cost_account")
    gross = _category(
        client,
        "Gross",
        posting="income_account",
        income_account_id=books["Costs billed"],
    )
    income = db_session.get(Account, books["income"]).name
    invoice = _invoice(
        client,
        books,
        [
            {"description": "Mileage", "rate": 10, "cost_category_id": back["id"]},
            {"description": "Copies", "rate": 5, "cost_category_id": gross["id"]},
            {
                "item_id": books["fee"],
                "description": "Prints",
                "rate": 2,
                "cost_category_id": gross["id"],
            },
        ],
    )
    assert _credits(db_session, invoice["id"]) == {income: 12, "Costs billed": 5}


def test_lines_that_make_no_sense_are_refused(client, books):
    row = _category(client, posting="cost_account")
    markup = {"description": "Markup", "rate": 5, "is_category_markup": True}
    two_accounts = _cost(books["review"], 300, 380, cost_category_id=row["id"])
    two_accounts["billed_costs"].append({"bill_line_id": books["prints"], "amount": 80})
    for line, status, says in (
        (markup, 400, "names no cost category"),
        (
            {
                **_cost(books["review"], 5),
                "cost_category_id": row["id"],
                "is_category_markup": True,
            },
            400,
            "bills a cost as well",
        ),
        (two_accounts, 400, "different accounts"),
        ({"description": "x", "rate": 1, "cost_category_id": 9999}, 404, "no cost cat"),
    ):
        r = client.post(
            "/api/invoices",
            json={
                "customer_id": books["customer"],
                "date": "2026-11-10",
                "lines": [line],
            },
        )
        assert r.status_code == status, r.text
        assert says in _detail(r)
    _put(client, f"{API}/{row['id']}", {"is_active": False})
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "lines": [{"description": "x", "rate": 1, "cost_category_id": row["id"]}],
        },
    )
    assert r.status_code == 400 and "not in use" in _detail(r)


def test_sales_figures_leave_out_a_cost_billed_back(client, books):
    row = _category(
        client, posting="cost_account", markup_account_id=books["Markup earned"]
    )
    invoice = _invoice(
        client,
        books,
        [
            {"item_id": books["fee"], "description": "Design", "rate": 1000},
            _cost(books["review"], 300, 330, cost_category_id=row["id"]),
        ],
    )

    def figures(basis):
        window = {"start_date": JAN, "end_date": DEC, "basis": basis}
        items = _get(client, "/api/reports/sales-by-item", **window)
        customers = _get(client, "/api/reports/income-by-customer", **window)
        return (
            sum(D(str(r["amount"])) for r in items["items"]),
            D(str(customers["total_sales"])),
        )

    assert figures("accrual") == (1030, 1030)
    _post(
        client,
        "/api/payments",
        {
            "customer_id": books["customer"],
            "date": "2026-11-20",
            "amount": 1330,
            "deposit_to_account_id": books["bank"],
            "allocations": [{"invoice_id": invoice["id"], "amount": 1330}],
        },
    )
    assert figures("cash") == (1030, 1030)


def test_the_iif_export_names_the_accounts_the_invoice_posted_to(client, books):
    row = _category(
        client, posting="cost_account", markup_account_id=books["Markup earned"]
    )
    _invoice(
        client,
        books,
        [_cost(books["review"], 300, 330, cost_category_id=row["id"])],
    )
    r = client.get("/api/iif/export/invoices")
    assert r.status_code == 200, r.text
    splits = [
        ln.split("\t")
        for ln in r.text.splitlines()
        if ln.startswith("SPL\t") and "INVOICE" in ln
    ]
    assert [(s[3], D(s[5])) for s in splits] == [
        ("Project consultants", D("-300")),
        ("Markup earned", D("-30")),
    ]


# ── the life of a billed cost ──────────────────────────────────────────────


def test_a_cost_billed_in_parts_keeps_its_remainder(client, db_session, books):
    row = _category(client, posting="cost_account")

    def left():
        costs = _get(client, f"/api/jobs/{books['job']}/unbilled-costs")["costs"]
        return {c["bill_line_id"]: D(c["unbilled"]) for c in costs}

    first = _invoice(
        client, books, [_cost(books["review"], 120, cost_category_id=row["id"])]
    )
    assert left()[books["review"]] == 180
    second = _invoice(
        client, books, [_cost(books["review"], 180, cost_category_id=row["id"])]
    )
    assert books["review"] not in left()
    assert "Project consultants" not in _balances(client, "accrual")
    # off the second invoice, its part is free again
    _put(
        client,
        f"/api/invoices/{second['id']}",
        {
            "lines": [{"description": "Design", "rate": 10}],
            "release_billed_costs": True,
        },
    )
    assert left()[books["review"]] == 180
    assert "Project consultants" not in _credits(db_session, second["id"])
    # and the first voided, all of it
    assert client.post(f"/api/invoices/{first['id']}/void").status_code == 200
    assert left()[books["review"]] == 300
    assert _balances(client, "accrual")["Project consultants"] == 300
    assert db_session.query(InvoiceLineCost).count() == 0


def _sent_back(line, *without):
    keep = ("item_id", "description", "quantity", "rate", "job_id", "is_taxable")
    out = {k: line[k] for k in keep}
    out["billed_costs"] = line["billed_costs"]
    out["cost_category_id"] = line["cost_category_id"]
    out["is_category_markup"] = line["is_category_markup"]
    return {k: v for k, v in out.items() if k not in without}


def test_a_saved_invoice_keeps_its_heading_and_accounts(client, db_session, books):
    row = _category(
        client, posting="cost_account", markup_account_id=books["Markup earned"]
    )
    lines = [
        _cost(books["review"], 300, cost_category_id=row["id"]),
        {
            "description": "Markup 10%",
            "rate": 30,
            "cost_category_id": row["id"],
            "is_category_markup": True,
        },
    ]
    invoice = _invoice(client, books, lines)
    url = f"/api/invoices/{invoice['id']}"
    was = {"Project consultants": 300, "Markup earned": 30}
    _put(
        client,
        f"{API}/{row['id']}",
        {
            "name": "Renamed",
            "posting": "item",
            "markup_account_id": None,
            "is_active": False,
        },
    )
    # an edit that sends no lines re-posts it as it was
    _put(client, url, {"tax_rate": 0.1})
    got = _credits(db_session, invoice["id"])
    assert {k: got[k] for k in was} == was
    saved = _get(client, url)["lines"]
    assert {ln["cost_category_name"] for ln in saved} == {"Outside consultants"}
    # an edit by a client that has never heard of categories keeps them
    unaware = [_sent_back(ln, "cost_category_id", "is_category_markup") for ln in saved]
    again = _put(client, url, {"lines": unaware})["lines"]
    assert [ln["cost_category_id"] for ln in again] == [row["id"]] * 2
    assert [ln["is_category_markup"] for ln in again] == [False, True]
    # its lines saved again, it reads the category as it is now
    assert {ln["cost_category_name"] for ln in again} == {"Renamed"}
    assert not set(was) & set(_credits(db_session, invoice["id"]))


def test_a_bills_line_billed_back_stays_on_its_account(client, db_session, books):
    row = _category(client, posting="cost_account")
    _invoice(client, books, [_cost(books["review"], 300, cost_category_id=row["id"])])

    def edit(account, status):
        first, second = books["bill_body"]["lines"]
        now = _get(client, f"/api/bills/{books['bill']}")["lines"]
        lines = [
            {
                "id": old["id"],
                "description": ln["description"],
                "account_id": acct,
                "quantity": 1,
                "rate": ln["rate"],
                "job_id": books["job"],
                "is_billable": True,
            }
            for old, ln, acct in (
                (now[0], first, account),
                (now[1], second, books["Project prints"]),
            )
        ]
        return _put(client, f"/api/bills/{books['bill']}", {"lines": lines}, status)

    refused = edit(books["Project prints"], 409)
    assert "posted it back to its account" in str(refused["detail"])
    assert _get(client, f"/api/bills/{books['bill']}")["lines"][0]["account_id"] == (
        books["Project consultants"]
    )
    edit(books["Project consultants"], 200)
    # nor does Reclassify move it alone
    db_session.expire_all()
    line = (
        db_session.query(TransactionLine)
        .filter(
            TransactionLine.account_id == books["Project consultants"],
            TransactionLine.debit > 0,
        )
        .one()
    )
    r = client.post(
        "/api/reclassify",
        json={"line_ids": [line.id], "account_id": books["Project prints"]},
    )
    assert r.status_code == 200, r.text
    assert "posted it back" in r.json()["skipped"][0]["reason"]


def test_copies_and_conversions_carry_the_category(client, db_session, books):
    row = _category(
        client,
        posting="cost_account",
        markup_account_id=books["Markup earned"],
    )
    income = db_session.get(Account, books["income"]).name
    invoice = _invoice(
        client,
        books,
        [
            _cost(books["review"], 300, cost_category_id=row["id"]),
            {
                "description": "Markup",
                "rate": 30,
                "cost_category_id": row["id"],
                "is_category_markup": True,
            },
        ],
    )
    copy = _post(client, f"/api/invoices/{invoice['id']}/duplicate", {}, 201)
    assert [ln["cost_category_id"] for ln in copy["lines"]] == [row["id"]] * 2
    assert all(ln["billed_costs"] == [] for ln in copy["lines"])
    # the copy bills no cost, so nothing goes back to a cost's account
    assert _credits(db_session, copy["id"]) == {income: 300, "Markup earned": 30}

    _put(client, f"/api/items/{books['fee']}", {"cost_category_id": row["id"]})
    estimate = _post(
        client,
        "/api/estimates",
        {
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "lines": [{"item_id": books["fee"], "description": "Trip", "rate": 40}],
        },
    )
    r = client.post(f"/api/estimates/{estimate['id']}/convert")
    assert r.status_code in (200, 201), r.text
    assert r.json()["lines"][0]["cost_category_id"] == row["id"]


def test_the_activity_names_the_category(client, books):
    row = _category(client)
    invoice = _invoice(client, books, [{"description": "Mileage", "rate": 10}])
    _put(
        client,
        f"/api/invoices/{invoice['id']}",
        {
            "lines": [
                {"description": "Mileage", "rate": 10, "cost_category_id": row["id"]}
            ]
        },
    )
    text = str(_get(client, "/api/activity", type="invoice", id=invoice["id"]))
    assert "Outside consultants" in text
    assert "cost_category" not in text and "post_account" not in text


# ── with none in use ───────────────────────────────────────────────────────


def test_with_none_in_use_a_billed_cost_posts_and_reads_as_before(
    client, db_session, books
):
    db_session.add(CostCategory(name="Consultant services", is_active=False))
    db_session.commit()
    income = db_session.get(Account, books["income"]).name
    invoice = _invoice(client, books, [_cost(books["review"], 300, 330)])
    line = db_session.query(InvoiceLine).filter_by(invoice_id=invoice["id"]).one()
    assert (
        line.cost_category_id,
        line.cost_category_name,
        line.cost_category_order,
        line.is_category_markup,
        line.post_account_id,
        line.markup_account_id,
    ) == (None, None, None, False, None, None)
    assert _credits(db_session, invoice["id"]) == {income: 330}
    entry = db_session.get(Invoice, invoice["id"]).transaction_id
    assert (
        db_session.query(TransactionLine).filter_by(transaction_id=entry).count() == 2
    )


# ── the printed invoice ────────────────────────────────────────────────────

_ADDED = re.compile(r"\{#cc#\}.*?\{#/cc#\}", re.S)


def _faces(db, invoice_id):
    """An invoice's page as it prints now, and as it prints from the
    template with everything the categories added to it taken out: the
    template as it was before them."""
    from app.services import pdf_service
    from app.services.settings_service import get_all_settings

    db.expire_all()
    invoice = db.get(Invoice, invoice_id)
    company = get_all_settings(db)
    now = pdf_service.render_invoice_html(invoice, company)
    env = pdf_service._jinja_env
    source = env.loader.get_source(env, "invoice_pdf.html")[0]
    before = _ADDED.sub("", source)
    assert before != source and "cost_sections" not in before
    template = env.from_string(before)
    real = env.get_template
    env.get_template = lambda name, *a, **k: (
        template if name == "invoice_pdf.html" else real(name, *a, **k)
    )
    try:
        was = pdf_service.render_invoice_html(invoice, company)
    finally:
        del env.get_template
    return now, was


LONG = "Site visit and written report. " * 40
PLAIN = {
    "one line": {"lines": [{"description": "Design", "rate": 100}]},
    "taxed, some lines not": {
        "tax_rate": 0.0825,
        "notes": "Thank you",
        "terms": "Net 30",
        "lines": [
            {"description": "Design", "rate": 100},
            {"description": "Permit", "rate": 40, "is_taxable": False},
            {"description": "Visit\nSecond line", "quantity": 2.5, "rate": 33.333},
        ],
    },
    "a long last line": {
        "lines": [
            {"description": "Design", "rate": 100},
            {"description": LONG, "rate": 5},
        ]
    },
    "long notes": {"notes": LONG, "lines": [{"description": "Design", "rate": 9}]},
    "three pages": {
        "lines": [{"description": f"Visit {n}", "rate": n + 1} for n in range(90)]
    },
}


@pytest.mark.parametrize("case", list(PLAIN))
def test_an_invoice_with_no_category_prints_as_it_always_has(
    client, db_session, books, case
):
    """Byte for byte, though the company has categories in use."""
    _category(client)
    extra = dict(PLAIN[case])
    invoice = _invoice(client, books, extra.pop("lines"), **extra)
    now, was = _faces(db_session, invoice["id"])
    assert now == was


def test_a_plainly_billed_cost_and_a_discount_print_as_they_always_have(
    client, db_session, books
):
    item = db_session.get(Item, books["fee"])
    item.allows_negative_price = True
    db_session.commit()
    invoice = _invoice(
        client,
        books,
        [
            _cost(books["review"], 300, 330),
            {"item_id": item.id, "description": "Less", "rate": -30},
        ],
    )
    now, was = _faces(db_session, invoice["id"])
    assert now == was


def _text(html):
    body = html[html.index('<table class="line-items">') :]
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


def _in_order(text, *words):
    at = 0
    for word in words:
        found = text.find(word, at)
        assert found >= 0, (word, text[at : at + 300])
        at = found + len(word)


@pytest.fixture
def grouped(client, books):
    """An invoice whose lines were typed out of order: two categories, one
    with its markup on a line of its own, and the firm's own two lines."""
    prints = _category(client, "Prints", sort_order=2)
    outside = _category(client, "Outside consultants", sort_order=1)
    return _invoice(
        client,
        books,
        [
            _cost(books["prints"], 80, 88, cost_category_id=prints["id"]),
            {"description": "Design work", "rate": 1000},
            _cost(books["review"], 300, cost_category_id=outside["id"]),
            {
                "description": "Markup 10%",
                "rate": 30,
                "cost_category_id": outside["id"],
                "is_category_markup": True,
            },
            {"description": "Site visit", "rate": 200},
        ],
        notes="Thank you",
    )


def test_categories_print_under_headings_with_their_figures(
    client, db_session, grouped
):
    now, was = _faces(db_session, grouped["id"])
    assert "cc-name" in now and "cc-name" not in was
    _in_order(
        _text(now),
        "Description",
        "Design work",
        "$1,000.00",
        "Site visit",
        "$200.00",
        "Outside consultants",
        "Framing review",
        "$300.00",
        "Subtotal $300.00",
        "Markup 10%",
        "$30.00",
        "Total Outside consultants $330.00",
        "Prints",
        "$88.00",
        "Total Prints $88.00",
        "Subtotal $1,618.00",
        "Total $1,618.00",
        "Thank you",
    )
    # one figure for a category with no markup line, and no heading over
    # the firm's own lines
    assert _text(now).count("Subtotal") == 2
    start = now.index("<tbody>")
    assert "cc-name" not in now[start : now.index("Design work", start)]
    # the header, the totals, the notes and the footer are untouched
    assert now[: now.index('<table class="line-items">')].startswith(
        was[: was.index('<table class="line-items">')].rstrip()
    )
    tail = '<tr class="doc-end">'
    assert now[now.index(tail) :] == was[was.index(tail) :]


def test_every_invoice_of_a_run_prints_its_categories(client, grouped, books):
    plain = _invoice(client, books, [{"description": "Design", "rate": 1}])
    r = client.get(
        "/api/invoices/print-preview", params={"ids": f"{plain['id']},{grouped['id']}"}
    )
    assert r.status_code == 200, r.text
    # the run keeps the first invoice's head: the rules come with the page
    assert "tbody.cc-keep" in r.text and "Total Prints" in r.text


def test_a_category_of_markup_alone_and_an_all_cost_invoice_print(
    client, db_session, books
):
    row = _category(client)
    invoice = _invoice(
        client,
        books,
        [
            {
                "description": "Handling",
                "rate": 15,
                "cost_category_id": row["id"],
                "is_category_markup": True,
            }
        ],
    )
    now, _was = _faces(db_session, invoice["id"])
    _in_order(
        _text(now), "Outside consultants", "Handling", "Total Outside consultants"
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_forms_lines_and_fields():
    root = Path(__file__).resolve().parent.parent
    out = subprocess.run(
        ["node", "--test", str(root / "tests/js/cost_categories_1206.test.cjs")],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr


# ── a draft with a line in a category ───────────────────────────────────────


@pytest.mark.parametrize("case", list(POSTINGS))
def test_a_draft_posts_where_the_same_invoice_saved_would(
    client, db_session, books, case
):
    """A draft is not in the books and bills no cost; posted, its entry
    credits the accounts its category posts to, as if it had been saved
    that way to begin with."""
    says, credits = POSTINGS[case]
    row = _category(
        client,
        **{k: books[v] if k.endswith("_account_id") else v for k, v in says.items()},
    )
    lines = [
        _cost(books["review"], 300, cost_category_id=row["id"]),
        {
            "description": "Markup 10%",
            "rate": 30,
            "cost_category_id": row["id"],
            "is_category_markup": True,
        },
    ]
    before = _balances(client, "accrual")
    draft = _post(
        client,
        "/api/invoices",
        {
            "customer_id": books["customer"],
            "date": "2026-11-10",
            "tax_rate": 0,
            "status": "draft",
            "lines": lines,
        },
    )
    assert draft["status"] == "draft"
    db_session.expire_all()
    assert db_session.get(Invoice, draft["id"]).transaction_id is None
    assert _balances(client, "accrual") == before
    assert [ln["cost_category_id"] for ln in draft["lines"]] == [row["id"]] * 2

    r = client.post(f"/api/invoices/{draft['id']}/post")
    assert r.status_code == 200, r.text
    posted = r.json()
    assert posted["status"] == "open"
    assert D(posted["total"]) == 330
    income = db_session.get(Account, books["income"]).name
    want = {income if k == "Service Income" else k: v for k, v in credits.items()}
    assert _credits(db_session, draft["id"]) == want
