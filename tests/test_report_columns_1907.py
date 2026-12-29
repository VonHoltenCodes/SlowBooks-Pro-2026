"""Income by Customer and Sales by Item: columns by day, week, month or
year (#1907).

Both reports take `columns`, the Profit & Loss's parameter (#478): one
column per day, Sunday-to-Saturday week, month or fiscal year of the
period and a Total column. The figure in the columns is the one that ties
to the P&L: Sales on Income by Customer, Amount on Sales by Item.

What is held here, on both bases: with `columns` the report's rows and
totals are the plain report's to the cent; a row's columns add up to its
Total; a column's rows add up to the column's total, which is the report's
(and the P&L's income) for that column's own dates. The CSV and the PDF
carry the same grid, more columns than the P&L allows are refused in its
sentence, and with no `columns` every answer is as it was.

The books: a three-line invoice whose lines do not divide evenly, paid in
three parts over three months (so the cash basis spreads cents over its
lines), a second customer's invoice paid in full, a credit memo, and money
received and never applied to an invoice.
"""

import csv
import io
from decimal import Decimal

import pytest

from app.models.contacts import Customer
from app.services.ledger_exports import (
    income_by_customer_grid_sections,
    sales_by_item_grid_sections,
)
from tests.test_cash_basis import _invoice, _payment

D = Decimal
QUARTER = "start_date=2026-10-01&end_date=2026-12-31"
# sixty days, the most a report by day carries
SIXTY_DAYS = "start_date=2026-10-01&end_date=2026-11-29"
# across the end of the fiscal (calendar) year
TWO_YEARS = "start_date=2026-10-01&end_date=2027-01-31"

REPORTS = {
    "income-by-customer": ("customer_id", "total_sales", "total_sales"),
    "sales-by-item": ("item_id", "amount", "total_amount"),
}
RANGES = {"day": SIXTY_DAYS, "week": QUARTER, "month": QUARTER, "year": TWO_YEARS}


def _get(client, path, qs):
    r = client.get(f"/api/reports/{path}?{qs}")
    assert r.status_code == 200, r.text
    return r.json()


def _item(client, name, rate):
    r = client.post(
        "/api/items", json={"name": name, "item_type": "service", "rate": rate}
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def books(client, db_session, seed_accounts, seed_customer):
    other = Customer(name="Second Customer", is_active=True)
    db_session.add(other)
    db_session.commit()
    gutters = _item(client, "Gutter cleaning", 33.33)
    spouts = _item(client, "Downspout repair", 50.01)
    first = _invoice(
        client,
        seed_customer.id,
        "2026-10-01",
        [
            {"item_id": gutters["id"], "quantity": 3, "rate": 33.33},
            {"item_id": spouts["id"], "rate": 50.01, "is_taxable": True},
            {"rate": 25, "is_taxable": True},
        ],
        tax_rate=0.1,
    )
    total = D(str(first["total"]))
    _payment(client, seed_customer.id, "2026-10-20", 40, [(first["id"], 40)])
    _payment(client, seed_customer.id, "2026-11-05", D("61.37"), [(first["id"], 61.37)])
    rest = total - D("101.37")
    _payment(client, seed_customer.id, "2026-12-10", rest, [(first["id"], rest)])
    second = _invoice(
        client,
        other.id,
        "2026-11-12",
        [{"item_id": gutters["id"], "quantity": 2, "rate": 200}],
    )
    _payment(client, other.id, "2026-11-30", 400, [(second["id"], 400)])
    # money in with no invoice to put it on: income on the cash basis
    _payment(client, other.id, "2026-10-15", 75)
    memo = client.post(
        "/api/credit-memos",
        json={
            "customer_id": other.id,
            "date": "2026-12-03",
            "tax_rate": "0",
            "lines": [
                {
                    "item_id": gutters["id"],
                    "description": "One visit credited",
                    "quantity": "1",
                    "rate": "200",
                }
            ],
        },
    )
    assert memo.status_code == 201, memo.text
    # a sale in the next year, for the columns by year
    _invoice(
        client,
        seed_customer.id,
        "2027-01-08",
        [{"item_id": spouts["id"], "quantity": 2, "rate": 50.01}],
    )
    return {"gutters": gutters["id"], "spouts": spouts["id"], "other": other.id}


def _without_columns(data: dict) -> dict:
    """The answer with what `columns` added taken off."""
    out = {
        k: v
        for k, v in data.items()
        if k not in ("columns_by", "columns", "unapplied_amounts")
    }
    out["items"] = [
        {k: v for k, v in row.items() if k != "amounts"} for row in data["items"]
    ]
    return out


def _lines(report: str, data: dict) -> list[tuple]:
    """(amounts, total) of every row of the grid."""
    _key, amount, _total = REPORTS[report]
    lines = [(row["amounts"], row[amount]) for row in data["items"]]
    if data.get("unapplied_amount") is not None:
        lines.append((data["unapplied_amounts"], data["unapplied_amount"]))
    return lines


def rows_of(text: str) -> list[list[str]]:
    """Every row of a CSV, its preamble included."""
    return list(csv.reader(io.StringIO(text)))


def _sum(values) -> Decimal:
    return sum((D(str(v)) for v in values), D("0"))


@pytest.mark.parametrize("basis", ["accrual", "cash"])
@pytest.mark.parametrize("by", ["day", "week", "month", "year"])
@pytest.mark.parametrize("report", sorted(REPORTS))
def test_the_columns_add_up_and_the_report_is_unchanged(
    client, books, report, by, basis
):
    _key, _amount, total_key = REPORTS[report]
    qs = f"{RANGES[by]}&basis={basis}"
    plain = _get(client, report, qs)
    grid = _get(client, report, f"{qs}&columns={by}")
    assert "columns" not in plain and "columns_by" not in plain
    assert all("amounts" not in row for row in plain["items"])
    assert grid["columns_by"] == by and grid["columns"]

    # the rows and the totals are the plain report's, to the cent
    assert _without_columns(grid) == plain

    lines = _lines(report, grid)
    assert lines
    for amounts, total in lines:
        assert len(amounts) == len(grid["columns"])
        assert _sum(amounts) == D(str(total))
    for n, col in enumerate(grid["columns"]):
        assert _sum(amounts[n] for amounts, _ in lines) == D(str(col["total"]))
        # the column is the report, and the P&L's income, for its own dates
        dates = f"start_date={col['start_date']}&end_date={col['end_date']}"
        own = _get(client, report, f"{dates}&basis={basis}")
        assert D(str(own[total_key])) == D(str(col["total"])), col["name"]
        pl = _get(client, "profit-loss", f"{dates}&basis={basis}")
        assert D(str(pl["total_income"])) == D(str(col["total"])), col["name"]
    assert _sum(c["total"] for c in grid["columns"]) == D(str(plain[total_key]))
    whole = _get(client, "profit-loss", qs)
    assert D(str(whole["total_income"])) == D(str(plain[total_key]))


def test_the_cash_basis_spreads_a_part_paid_invoice_to_the_cent(client, books):
    """The invoice paid in three parts: each month's payment is spread
    over its three lines, a cent of rounding and all, and an item's three
    months still add up to what the whole quarter gives it."""
    grid = _get(client, "sales-by-item", f"{QUARTER}&basis=cash&columns=month")
    assert [c["name"] for c in grid["columns"]] == ["Oct 2026", "Nov 2026", "Dec 2026"]
    rows = {r["item_id"]: r for r in grid["items"]}
    spouts, no_item = rows[books["spouts"]], rows[None]
    assert spouts["amount"] == 50.01 and no_item["amount"] == 25.0
    assert all(spouts["amounts"]) and all(no_item["amounts"])
    assert _sum(spouts["amounts"]) == D("50.01")
    assert _sum(no_item["amounts"]) == D("25.00")
    # money received and not applied is a row of its own, in its month
    assert grid["unapplied_amount"] == 75.0
    assert grid["unapplied_amounts"] == [75.0, 0.0, 0.0]


def test_what_each_kind_of_column_is_called(client, books):
    def names(qs, by, report="income-by-customer"):
        return [
            c["name"] for c in _get(client, report, f"{qs}&columns={by}")["columns"]
        ]

    days = names("start_date=2026-10-30&end_date=2026-11-01", "day")
    assert days == ["Oct 30, 2026", "Oct 31, 2026", "Nov 1, 2026"]
    weeks = names("start_date=2026-10-01&end_date=2026-10-20", "week", "sales-by-item")
    assert weeks == ["Oct 1–3, 2026", "Oct 4–10, 2026", "Oct 11–17, 2026"] + [
        "Oct 18–20, 2026"
    ]
    assert names(QUARTER, "month") == ["Oct 2026", "Nov 2026", "Dec 2026"]
    # a whole fiscal year by its name, a part of one by its own dates
    assert names("start_date=2026-01-01&end_date=2027-01-31", "year") == [
        "2026",
        "Jan 1–31, 2027",
    ]
    col = _get(client, "sales-by-item", f"{TWO_YEARS}&columns=year")["columns"][0]
    assert (col["start_date"], col["end_date"]) == ("2026-10-01", "2026-12-31")
    assert col["key"] == "2026-10-01_2026-12-31"


def test_a_year_is_the_fiscal_year(client, books):
    r = client.put("/api/settings", json={"fiscal_year_start_month": 11})
    assert r.status_code == 200, r.text
    grid = _get(client, "income-by-customer", f"{TWO_YEARS}&columns=year")
    assert [(c["start_date"], c["end_date"]) for c in grid["columns"]] == [
        ("2026-10-01", "2026-10-31"),
        ("2026-11-01", "2027-01-31"),
    ]
    whole = _get(
        client, "income-by-customer", "start_date=2026-11-01&end_date=2027-10-31"
    )
    assert whole["total_sales"]
    named = _get(
        client,
        "income-by-customer",
        "start_date=2026-11-01&end_date=2027-10-31&columns=year",
    )
    assert [c["name"] for c in named["columns"]] == ["FY2027"]
    assert named["columns"][0]["total"] == whole["total_sales"]


@pytest.mark.parametrize("report", sorted(REPORTS))
def test_too_many_columns_are_refused_in_a_sentence(client, books, report):
    base = f"/api/reports/{report}"

    def refused(qs, ending, suffix=""):
        r = client.get(f"{base}{suffix}?{qs}")
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == (
            f"At most 60 columns: choose a shorter period{ending}"
        )

    # sixty days are carried, sixty-one are not
    assert client.get(f"{base}?{SIXTY_DAYS}&columns=day").status_code == 200
    refused("start_date=2026-10-01&end_date=2026-11-30&columns=day", " or weeks")
    refused("start_date=2025-01-01&end_date=2026-12-31&columns=week", " or months")
    refused("start_date=2020-01-01&end_date=2026-12-31&columns=month", " or years")
    refused("start_date=1950-01-01&end_date=2026-12-31&columns=year", "")
    # the CSV and the PDF say the same, and make no file
    refused(
        "start_date=2026-10-01&end_date=2026-11-30&columns=day", " or weeks", "/csv"
    )
    refused(
        "start_date=2026-10-01&end_date=2026-11-30&columns=day", " or weeks", "/pdf"
    )
    # a choice these reports do not have
    for suffix in ("", "/csv", "/pdf"):
        r = client.get(f"{base}{suffix}?{QUARTER}&columns=quarter")
        assert r.status_code == 422, r.text
        assert r.json()["detail"] == (
            "columns must be day, week, month, year or left out"
        )
    # an empty choice is no choice
    assert "columns" not in _get(client, report, f"{QUARTER}&columns=")


def test_the_csv_is_the_grid(client, books):
    r = client.get(f"/api/reports/income-by-customer/csv?{QUARTER}&columns=month")
    assert r.status_code == 200, r.text
    assert "Income-by-Customer-by-month_2026-10-01_2026-12-31.csv" in (
        r.headers["content-disposition"]
    )
    rows = rows_of(r.text)
    assert rows[1] == ["Report", "Income by Customer by Month"]
    assert rows[2][1].endswith("(accrual basis)")
    data = _get(client, "income-by-customer", f"{QUARTER}&columns=month")
    head = rows.index(["Customer", "Oct 2026", "Nov 2026", "Dec 2026", "Total"])
    body = rows[head + 1 :]
    assert [row[0] for row in body] == [i["customer_name"] for i in data["items"]] + [
        "TOTAL"
    ]
    for row, item in zip(body, data["items"]):
        assert [D(x) for x in row[1:-1]] == [D(str(x)) for x in item["amounts"]]
        assert D(row[-1]) == D(str(item["total_sales"]))
    assert D(body[-1][-1]) == D(str(data["total_sales"]))
    assert _sum(body[-1][1:-1]) == D(str(data["total_sales"]))

    r = client.get(f"/api/reports/sales-by-item/csv?{QUARTER}&columns=week&basis=cash")
    assert r.status_code == 200, r.text
    assert "Sales-by-Item-by-week_2026-10-01_2026-12-31.csv" in (
        r.headers["content-disposition"]
    )
    rows = rows_of(r.text)
    assert rows[1] == ["Report", "Sales by Item by Week"]
    assert rows[2][1].endswith("(cash basis)")
    data = _get(client, "sales-by-item", f"{QUARTER}&columns=week&basis=cash")
    head = next(n for n, row in enumerate(rows) if row and row[0] == "Item")
    assert rows[head] == ["Item"] + [c["name"] for c in data["columns"]] + ["Total"]
    body = {row[0]: row for row in rows[head + 1 :]}
    assert D(body["Payments received, not yet applied"][-1]) == D("75.00")
    assert D(body["TOTAL"][-1]) == D(str(data["total_amount"]))
    for row in body.values():
        assert _sum(row[1:-1]) == D(row[-1])


def test_without_columns_the_csv_is_as_it_was(client, books):
    r = client.get(f"/api/reports/income-by-customer/csv?{QUARTER}")
    assert "Income-by-Customer_2026-10-01_2026-12-31.csv" in (
        r.headers["content-disposition"]
    )
    rows = rows_of(r.text)
    assert rows[1] == ["Report", "Income by Customer"]
    assert ["Customer", "Invoices & Receipts", "Sales", "Sales Tax", "Paid"] == (
        next(row for row in rows if row and row[0] == "Customer")[:5]
    )
    r = client.get(f"/api/reports/sales-by-item/csv?{QUARTER}")
    assert "Sales-by-Item_2026-10-01_2026-12-31.csv" in r.headers["content-disposition"]
    rows = rows_of(r.text)
    assert rows[1] == ["Report", "Sales by Item"]
    assert rows[4][:4] == ["Item", "Type", "Quantity", "Amount"]


def test_the_pdf_sections_are_the_grid_over_as_many_pages_as_it_needs(client, books):
    data = _get(client, "income-by-customer", f"{QUARTER}&columns=month")
    (s,) = income_by_customer_grid_sections(data)
    assert s["title"] == "Income by Customer by Month"
    assert s["period"] == "2026-10-01 — 2026-12-31 (accrual basis)"
    assert s["columns"] == ["Customer", "Oct 2026", "Nov 2026", "Dec 2026", "Total"]
    assert s["rows"][-1]["style"] == "grand-total"
    assert s["rows"][-1]["cells"][0] == "TOTAL"
    assert s["rows"][-1]["cells"][-1] == f"${D(str(data['total_sales'])):,.2f}"
    assert "Each column is Sales for its own dates" in s["note"]

    # fourteen weeks: eight columns to a landscape page, as the P&L's grid
    data = _get(client, "sales-by-item", f"{QUARTER}&columns=week&basis=cash")
    assert len(data["columns"]) == 14
    first, second = sales_by_item_grid_sections(data)
    assert first["title"] == second["title"] == "Sales by Item by Week"
    assert len(first["columns"]) == 10 and len(second["columns"]) == 8
    assert first["columns"][0] == second["columns"][0] == "Item"
    assert first["columns"][-1] == second["columns"][-1] == "Total"
    assert first["period"].endswith(
        "(cash basis) · columns 1–8 of 14 (page 1 of 2; Total is across every column)"
    )
    assert "columns 9–14 of 14 (page 2 of 2" in second["period"]
    names = [row["cells"][0] for row in first["rows"]]
    assert names[-2:] == ["Payments received, not yet applied", "TOTAL"]
    # the Total column is on every page
    assert [r["cells"][-1] for r in first["rows"]] == [
        r["cells"][-1] for r in second["rows"]
    ]


def test_the_pdfs_render_with_columns(client, books):
    r = client.get(f"/api/reports/income-by-customer/pdf?{QUARTER}&columns=month")
    assert r.status_code == 200, r.text
    assert r.content[:4] == b"%PDF"
    assert "Income-by-Customer-by-month_" in r.headers["content-disposition"]
    r = client.get(f"/api/reports/sales-by-item/pdf?{QUARTER}&columns=week&basis=cash")
    assert r.status_code == 200, r.text
    assert r.content[:4] == b"%PDF"
    assert "Sales-by-Item-by-week_" in r.headers["content-disposition"]


def test_the_print_page_carries_the_columns(client, books):
    r = client.get(f"/api/reports/sales-by-item/print?{QUARTER}&columns=month")
    assert r.status_code == 200, r.text
    assert "Sales by Item by Month" in r.text and "Nov 2026" in r.text


def test_a_row_that_nets_to_nothing_still_shows_its_columns(client, books):
    """An item sold in one month and credited in full in the next has no
    row on the report for both months together; with columns it has one,
    so each month adds up."""
    visit = _item(client, "Site visit", 90)
    _invoice(
        client, books["other"], "2027-03-10", [{"item_id": visit["id"], "rate": 90}]
    )
    memo = client.post(
        "/api/credit-memos",
        json={
            "customer_id": books["other"],
            "date": "2027-04-02",
            "tax_rate": "0",
            "lines": [
                {
                    "item_id": visit["id"],
                    "description": "Visit credited",
                    "quantity": "1",
                    "rate": "90",
                }
            ],
        },
    )
    assert memo.status_code == 201, memo.text
    qs = "start_date=2027-03-01&end_date=2027-04-30&basis=accrual"
    grid = _get(client, "sales-by-item", f"{qs}&columns=month")
    row = next(r for r in grid["items"] if r["item_id"] == visit["id"])
    assert row["amounts"] == [90.0, -90.0] and row["amount"] == 0.0
    assert [c["total"] for c in grid["columns"]] == [90.0, -90.0]
    assert grid["total_amount"] == _get(client, "sales-by-item", qs)["total_amount"]


def test_money_received_and_paid_back_keeps_its_row_on_the_cash_basis(client, books):
    """Money received in one month and refunded in the next, never applied:
    for both months together the cash report has no row for it. With
    columns the row is there, for and against, and the months add up."""
    bank = next(
        a for a in client.get("/api/accounts").json() if a["account_number"] == "1000"
    )
    paid = _payment(client, books["other"], "2027-05-05", 60)
    r = client.post(
        f"/api/payments/{paid['id']}/refund",
        json={"date": "2027-06-02", "account_id": bank["id"]},
    )
    assert r.status_code == 201, r.text
    qs = "start_date=2027-05-01&end_date=2027-06-30&basis=cash"
    plain = _get(client, "sales-by-item", qs)
    assert plain["unapplied_amount"] is None
    grid = _get(client, "sales-by-item", f"{qs}&columns=month")
    assert grid["unapplied_label"] == "Payments received, not yet applied"
    assert grid["unapplied_amount"] == 0.0
    assert grid["unapplied_amounts"] == [60.0, -60.0]
    assert [c["total"] for c in grid["columns"]] == [60.0, -60.0]
    assert grid["total_amount"] == plain["total_amount"] == 0.0
    for report in REPORTS:
        for col in _get(client, report, f"{qs}&columns=month")["columns"]:
            dates = f"start_date={col['start_date']}&end_date={col['end_date']}"
            pl = _get(client, "profit-loss", f"{dates}&basis=cash")
            assert pl["total_income"] == col["total"], (report, col["name"])
    ibc = _get(client, "income-by-customer", f"{qs}&columns=month")
    (row,) = [i for i in ibc["items"] if i["customer_id"] == books["other"]]
    assert row["amounts"] == [60.0, -60.0] and row["total_sales"] == 0.0


def test_a_saved_report_keeps_its_columns(client, books):
    for report_type in ("income_by_customer", "sales_by_item"):
        r = client.post(
            "/api/saved-reports",
            json={
                "name": f"{report_type} by month",
                "report_type": report_type,
                "parameters": {
                    "start_date": "2026-10-01",
                    "end_date": "2026-12-31",
                    "columns": "month",
                },
            },
        )
        assert r.status_code in (200, 201), r.text
    saved = client.get("/api/saved-reports").json()
    kept = {s["report_type"]: s["parameters"]["columns"] for s in saved}
    assert kept == {"income_by_customer": "month", "sales_by_item": "month"}
