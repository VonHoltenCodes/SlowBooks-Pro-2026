"""The Profit & Loss with one column per week.

`columns=week` cuts the period into Sunday-to-Saturday weeks, the first and
last clipped to the dates asked, each column named by its own dates. It is
the month and quarter grid otherwise (#478): every column ties to the plain
P&L for its own dates and the Total column to the whole period's. The books
are test_pl_detail's: March, April and May lines."""

from decimal import Decimal

from tests.test_pl_columns import KEYS, _get, _pl
from tests.test_pl_detail import books_fixture  # noqa: F401

D = Decimal
APRIL = "start_date=2026-04-01&end_date=2026-04-30"


def test_april_by_week(client, books):
    d = _get(client, f"/api/reports/profit-loss?{APRIL}&columns=week")
    assert d["columns_by"] == "week"
    assert [c["name"] for c in d["columns"]] == [
        "Apr 1–4, 2026",
        "Apr 5–11, 2026",
        "Apr 12–18, 2026",
        "Apr 19–25, 2026",
        "Apr 26–30, 2026",
    ]
    for c in d["columns"]:
        plain = _pl(client, c["start_date"], c["end_date"])
        for col_key, pl_key in KEYS.items():
            assert c[col_key] == plain[pl_key], (c["name"], col_key)
    whole = _pl(client, "2026-04-01", "2026-04-30")
    for col_key, pl_key in KEYS.items():
        assert d[f"total_{col_key}"] == whole[pl_key], col_key
    for rows in d["accounts"].values():
        for a in rows:
            assert sum(D(str(x)) for x in a["amounts"]) == D(str(a["total"]))


def test_a_week_across_two_months_and_a_one_day_week(client, books):
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2026-03-29&end_date=2026-04-05"
        "&columns=week",
    )
    assert [c["name"] for c in d["columns"]] == ["Mar 29–Apr 4, 2026", "Apr 5, 2026"]


def test_a_week_across_new_year_names_both_years(client, books):
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2025-12-28&end_date=2026-01-10"
        "&columns=week",
    )
    assert [c["name"] for c in d["columns"]] == [
        "Dec 28, 2025–Jan 3, 2026",
        "Jan 4–10, 2026",
    ]


def test_too_many_weeks_is_refused(client, books):
    r = client.get(
        "/api/reports/profit-loss?start_date=2025-01-01&end_date=2026-12-31"
        "&columns=week"
    )
    assert r.status_code == 400
    assert "At most" in r.json()["detail"]


def test_the_spreadsheet_names_the_weeks(client, books):
    csv = client.get(f"/api/reports/profit-loss/csv?{APRIL}&columns=week")
    assert csv.status_code == 200, csv.text[:300]
    assert "by-week" in csv.headers["content-disposition"]
    assert "Apr 5–11, 2026" in csv.text


def test_the_pdf_names_the_weeks(client, books):
    pdf = client.get(f"/api/reports/profit-loss/pdf?{APRIL}&columns=week")
    assert pdf.status_code == 200, pdf.text[:300]
    assert "by-week" in pdf.headers["content-disposition"]
