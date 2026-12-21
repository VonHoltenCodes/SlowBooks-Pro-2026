"""Budgets by fiscal year on a Months calendar (#1517).

Budgets stay stored by calendar year and month: nothing moves. A company
whose fiscal year starts in July reads FY2027's budget in place, July to
December 2026 and January to June 2027, saves each month under the
calendar year it really is, and Budget vs Actual compares the same twelve
months with their own actuals. `year` keeps reading a calendar year, and a
company whose fiscal year is the calendar year sees what it always saw.
"""

import re
from datetime import date

from app.services import budget_periods
from app.services import fiscal_calendar as fc

JULY = fc.FiscalCalendar(start_month=7)
JANUARY = fc.FiscalCalendar(start_month=1)
FY2027 = [(2026, m) for m in range(7, 13)] + [(2027, m) for m in range(1, 7)]


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


def _july(client):
    _ok(client.put("/api/settings", json={"fiscal_year_start_month": "7"}))


def _post_actual(client, accounts, when, income=None, expense=None):
    lines = []
    if income:
        lines += [
            {"account_id": accounts["1000"].id, "debit": str(income), "credit": "0"},
            {"account_id": accounts["4000"].id, "debit": "0", "credit": str(income)},
        ]
    if expense:
        lines += [
            {"account_id": accounts["6000"].id, "debit": str(expense), "credit": "0"},
            {"account_id": accounts["1000"].id, "debit": "0", "credit": str(expense)},
        ]
    _ok(
        client.post(
            "/api/journal",
            json={"date": when.isoformat(), "description": "1517", "lines": lines},
        )
    )


def _by_month(accounts, number, slots, amounts):
    return [
        {"account_id": accounts[number].id, "year": y, "month": m, "amount": a}
        for (y, m), a in zip(slots, amounts)
    ]


def _heads(page):
    head = page.split("<thead>", 1)[1].split("</thead>", 1)[0]
    return [
        re.sub(r"<[^>]+>", "", t).strip()
        for t in re.findall(r"<th[^>]*>(.*?)</th>", head, re.S)
    ]


# ── the months of a fiscal year ──────────────────────────────────────────


def test_a_july_fiscal_year_is_july_to_june_by_its_name():
    assert budget_periods.fiscal_months(JULY, 2027) == FY2027
    assert budget_periods.months_year_bounds(JULY, 2027) == (
        date(2026, 7, 1),
        date(2027, 6, 30),
    )
    # a January start is the calendar year, as always
    assert budget_periods.fiscal_months(JANUARY, 2026) == [
        (2026, m) for m in range(1, 13)
    ]
    assert budget_periods.months_year_bounds(JANUARY, 2026) == (
        date(2026, 1, 1),
        date(2026, 12, 31),
    )
    assert budget_periods.month_entry(2026, 7) == {
        "key": "2026-07",
        "year": 2026,
        "month": 7,
        "name": "Jul",
        "label": "Jul 2026",
    }


# ── reading and saving in place ──────────────────────────────────────────


def test_fiscal_2027_reads_july_to_june_and_saves_each_month_in_place(
    client, seed_accounts
):
    _july(client)
    cal = _ok(client.get("/api/budgets/calendar?fiscal_year=2027"))
    assert cal["basis"] == "month"
    assert cal["label"] == "FY2027"
    assert (cal["start_date"], cal["end_date"]) == ("2026-07-01", "2027-06-30")
    assert [(m["year"], m["month"]) for m in cal["months"]] == FY2027
    assert cal["months"][0]["label"] == "Jul 2026"
    assert cal["sentence"].startswith("Fiscal year FY2027 runs from")

    # a budget entered by calendar year before: 2026 and 2027, every month
    acct = seed_accounts["6000"].id
    entered = [
        {"account_id": acct, "year": y, "month": m, "amount": y - 2000 + m / 100}
        for y in (2026, 2027)
        for m in range(1, 13)
    ]
    assert _ok(client.post("/api/budgets/bulk", json=entered)) == {"saved": 24}

    rows = _ok(client.get("/api/budgets?fiscal_year=2027"))
    assert [(r["year"], r["month"]) for r in rows] == FY2027
    assert [float(r["amount"]) for r in rows] == [
        26.07,
        26.08,
        26.09,
        26.1,
        26.11,
        26.12,
        27.01,
        27.02,
        27.03,
        27.04,
        27.05,
        27.06,
    ]

    # saving a fiscal column writes that month of its own calendar year
    _ok(
        client.post(
            "/api/budgets/bulk",
            json=[
                {"account_id": acct, "year": 2026, "month": 9, "amount": 900},
                {"account_id": acct, "year": 2027, "month": 3, "amount": 300},
            ],
        )
    )
    cal_2026 = {
        r["month"]: float(r["amount"])
        for r in _ok(client.get("/api/budgets?year=2026"))
    }
    cal_2027 = {
        r["month"]: float(r["amount"])
        for r in _ok(client.get("/api/budgets?year=2027"))
    }
    assert cal_2026[9] == 900 and cal_2027[3] == 300
    # nothing else moved, nothing was added
    assert cal_2026[3] == 26.03 and cal_2027[9] == 27.09
    assert len(cal_2026) == len(cal_2027) == 12

    # the neighboring fiscal year holds the other halves
    rows = _ok(client.get("/api/budgets?fiscal_year=2026"))
    assert [(r["year"], r["month"]) for r in rows] == [(2026, m) for m in range(1, 7)]
    # one account's months only
    other = seed_accounts["4000"].id
    assert _ok(client.get(f"/api/budgets?fiscal_year=2027&account_id={other}")) == []


def test_budget_vs_actual_by_fiscal_year_ties_to_the_same_months(client, seed_accounts):
    _july(client)
    acct = seed_accounts["6000"].id
    income = seed_accounts["4000"].id
    items = [
        {"account_id": acct, "year": y, "month": m, "amount": 100} for y, m in FY2027
    ] + [
        # outside FY2027: never counted
        {"account_id": acct, "year": 2026, "month": 6, "amount": 5000},
        {"account_id": acct, "year": 2027, "month": 7, "amount": 5000},
        {"account_id": income, "year": 2027, "month": 1, "amount": 1000},
    ]
    _ok(client.post("/api/budgets/bulk", json=items))
    _post_actual(client, seed_accounts, date(2026, 7, 15), expense="40")
    _post_actual(client, seed_accounts, date(2027, 6, 30), expense="160")
    _post_actual(client, seed_accounts, date(2027, 1, 10), income="1200")
    # outside FY2027
    _post_actual(client, seed_accounts, date(2026, 6, 30), expense="7000")
    _post_actual(client, seed_accounts, date(2027, 7, 1), expense="7000")

    data = _ok(client.get("/api/budgets/variance?fiscal_year=2027"))
    assert data["label"] == "FY2027"
    assert data["basis"] == "month"
    assert (data["start_date"], data["end_date"]) == ("2026-07-01", "2027-06-30")
    assert [(c["year"], c["month"]) for c in data["columns"]] == FY2027
    by_id = {a["account_id"]: a for a in data["accounts"]}
    exp = by_id[acct]
    assert [(m["year"], m["month"]) for m in exp["months"]] == FY2027
    assert exp["months"][0] == {
        "year": 2026,
        "month": 7,
        "budget": 100.0,
        "actual": 40.0,
        "variance": 60.0,
    }
    assert exp["months"][-1] == {
        "year": 2027,
        "month": 6,
        "budget": 100.0,
        "actual": 160.0,
        "variance": -60.0,
    }
    assert (exp["total_budget"], exp["total_actual"], exp["total_variance"]) == (
        1200.0,
        200.0,
        1000.0,
    )
    inc = by_id[income]
    jan = next(m for m in inc["months"] if m["month"] == 1)
    assert (jan["year"], jan["budget"], jan["actual"]) == (2027, 1000.0, 1200.0)
    assert (inc["total_budget"], inc["total_actual"]) == (1000.0, 1200.0)

    # the calendar-year read of the same company is unchanged: 2027 is
    # January to December 2027
    cal = _ok(client.get("/api/budgets/variance?year=2027"))
    assert set(cal) == {"year", "accounts"}
    exp27 = next(a for a in cal["accounts"] if a["account_id"] == acct)
    assert [m["month"] for m in exp27["months"]] == list(range(1, 13))
    assert "year" not in exp27["months"][0]
    assert exp27["months"][6]["budget"] == 5000.0

    # the print page is the same twelve months, with their years
    page = client.get("/api/budgets/variance/print?fiscal_year=2027").text
    assert _heads(page) == [
        "",
        *[budget_periods.month_entry(y, m)["label"] for y, m in FY2027],
        "Total",
    ]
    assert re.search(r'class="report-meta">\s*FY2027: Jul 1, 2026–Jun 30, 2027', page)
    assert "$1,000.00" in page

    sheet = client.get("/api/budgets/print?fiscal_year=2027").text
    assert _heads(sheet) == [
        "Account",
        *[budget_periods.month_entry(y, m)["label"] for y, m in FY2027],
        "Total",
    ]
    assert "$1,200.00" in sheet


def test_a_calendar_year_company_answers_as_before(client, seed_accounts):
    acct = seed_accounts["6000"].id
    items = [
        {"account_id": acct, "year": 2026, "month": m, "amount": m}
        for m in range(1, 13)
    ]
    _ok(client.post("/api/budgets/bulk", json=items))
    _post_actual(client, seed_accounts, date(2026, 2, 3), expense="4.50")

    cal = _ok(client.get("/api/budgets/calendar?year=2026"))
    assert set(cal) == {
        "basis",
        "year",
        "label",
        "periods",
        "has_quarters",
        "monthly_years",
    }
    before = _ok(client.get("/api/budgets/variance?year=2026"))
    assert set(before) == {"year", "accounts"}
    # fiscal 2026 of a January company is calendar 2026, month for month
    fy = _ok(client.get("/api/budgets/variance?fiscal_year=2026"))
    assert fy["label"] == "2026"
    (a,) = before["accounts"]
    (b,) = fy["accounts"]
    assert [{k: v for k, v in m.items() if k != "year"} for m in b["months"]] == a[
        "months"
    ]
    assert (b["total_budget"], b["total_actual"], b["total_variance"]) == (
        a["total_budget"],
        a["total_actual"],
        a["total_variance"],
    )
    rows = _ok(client.get("/api/budgets?year=2026"))
    assert [r["id"] for r in _ok(client.get("/api/budgets?fiscal_year=2026"))] == [
        r["id"] for r in rows
    ]
    page = client.get("/api/budgets/print?year=2026").text
    assert _heads(page) == ["Account", *budget_periods.MONTH_NAMES]


def test_the_calendar_year_parameters_still_answer_on_a_july_company(
    client, seed_accounts
):
    _july(client)
    acct = seed_accounts["6000"].id
    items = [
        {"account_id": acct, "year": 2026, "month": m, "amount": 10}
        for m in range(1, 13)
    ]
    _ok(client.post("/api/budgets/bulk", json=items))
    rows = _ok(client.get("/api/budgets?year=2026"))
    assert [r["month"] for r in rows] == list(range(1, 13))
    data = _ok(client.get("/api/budgets/variance?year=2026"))
    assert set(data) == {"year", "accounts"}
    assert [m["month"] for m in data["accounts"][0]["months"]] == list(range(1, 13))
    cal = _ok(client.get("/api/budgets/calendar?year=2026"))
    assert cal["label"] == "2026" and "months" not in cal
    page = client.get("/api/budgets/print?year=2026").text
    assert _heads(page) == ["Account", *budget_periods.MONTH_NAMES]
    page = client.get("/api/budgets/variance/print?year=2026").text
    assert re.search(r'class="report-meta">\s*2026<br>', page)


def test_fiscal_year_refusals(client, seed_accounts):
    _july(client)
    for url in (
        "/api/budgets?year=2026&fiscal_year=2027",
        "/api/budgets/variance?year=2026&fiscal_year=2027",
        "/api/budgets/calendar?year=2026&fiscal_year=2027",
        "/api/budgets/print?year=2026&fiscal_year=2027",
    ):
        r = client.get(url)
        assert r.status_code == 422, url
        assert "not both" in r.json()["detail"]
    r = client.get("/api/budgets/variance")
    assert r.status_code == 422
    assert "fiscal_year" in r.json()["detail"]
    for url in (
        "/api/budgets?fiscal_year=2027&basis=period",
        "/api/budgets/variance?fiscal_year=2027&columns=quarter",
    ):
        assert client.get(url).status_code == 422, url


def test_fiscal_year_on_a_period_calendar_is_the_year_by_period(client, seed_accounts):
    rule = {
        "fiscal_calendar": "periods_13",
        "fiscal_year_end_weekday": "saturday",
        "fiscal_year_end_month": "12",
        "fiscal_year_end_rule": "last",
        "fiscal_extra_week_period": "last",
    }
    _ok(client.put("/api/settings", json=rule))
    acct = seed_accounts["6000"].id
    _ok(
        client.post(
            "/api/budgets/bulk",
            json=[{"account_id": acct, "year": 2026, "period": 2, "amount": 20}],
        )
    )
    assert _ok(client.get("/api/budgets/calendar?fiscal_year=2026")) == _ok(
        client.get("/api/budgets/calendar?year=2026")
    )
    rows = _ok(client.get("/api/budgets?fiscal_year=2026"))
    assert [(r["year"], r["period"]) for r in rows] == [(2026, 2)]
    a = _ok(client.get("/api/budgets/variance?fiscal_year=2026"))
    b = _ok(client.get("/api/budgets/variance?year=2026"))
    assert a == b
    # the monthly budgets kept from before go by calendar year
    r = client.get("/api/budgets/variance?fiscal_year=2026&basis=month")
    assert r.status_code == 422


def test_the_api_document_names_fiscal_year(client):
    doc = _ok(client.get("/openapi.json"))
    for path in (
        "/api/budgets",
        "/api/budgets/variance",
        "/api/budgets/calendar",
        "/api/budgets/print",
        "/api/budgets/variance/print",
    ):
        params = {p["name"]: p for p in doc["paths"][path]["get"]["parameters"]}
        assert "year" in params and "fiscal_year" in params, path
        assert params["fiscal_year"].get("description"), path
