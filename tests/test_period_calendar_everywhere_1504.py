"""Everywhere else that said "month" (#1504, part 5): on a period fiscal
calendar the dashboard's month cards count by fiscal period, analytics
offers the fiscal period and quarter, and the Financial Statements Pack
names a whole fiscal period, quarter or year in words. A company on months
sees exactly what it saw before.

Dates worked out by hand, year end the last Saturday of December:
FY2026 runs Sunday, December 28, 2025 through Saturday, December 26, 2026
(52 weeks); FY2025 December 29, 2024 through December 27, 2025; FY2022
December 26, 2021 through December 31, 2022 (53 weeks).
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import AccountType
from app.services import fiscal_calendar as fc
from app.services import statements_pack as sp

D = date
P13 = fc.FiscalCalendar(scheme="periods_13", end_weekday=5, end_month=12)
Q445 = fc.FiscalCalendar(scheme="445", end_weekday=5, end_month=12)

RULE = {
    "fiscal_year_end_weekday": "saturday",
    "fiscal_year_end_month": "12",
    "fiscal_year_end_rule": "last",
    "fiscal_extra_week_period": "last",
}
P13_RULE = {"fiscal_calendar": "periods_13", **RULE}
Q445_RULE = {"fiscal_calendar": "445", **RULE}


def _frozen_date(frozen: date):
    class _Frozen(date):
        @classmethod
        def today(cls):
            return cls(frozen.year, frozen.month, frozen.day)

    return _Frozen


def _freeze(monkeypatch, today: date):
    from app.routes import analytics as analytics_route
    from app.services import analytics, dashboard_widgets

    for mod in (dashboard_widgets, analytics, analytics_route):
        monkeypatch.setattr(mod, "date", _frozen_date(today))


def _pick(seed_accounts, acct_type):
    return [a for a in seed_accounts.values() if a.account_type == acct_type][0].id


def _post(db, debit_id, credit_id, amount, when):
    from app.models.transactions import Transaction, TransactionLine

    txn = Transaction(
        date=when, reference="T1504", description="period test", source_type="journal"
    )
    db.add(txn)
    db.flush()
    db.add_all(
        [
            TransactionLine(
                transaction_id=txn.id,
                account_id=debit_id,
                debit=Decimal(str(amount)),
                credit=Decimal("0"),
            ),
            TransactionLine(
                transaction_id=txn.id,
                account_id=credit_id,
                debit=Decimal("0"),
                credit=Decimal(str(amount)),
            ),
        ]
    )
    db.commit()


def _books(db, seed_accounts, entries):
    """entries: (date, income, expense) posted against the first asset."""
    income = _pick(seed_accounts, AccountType.INCOME)
    expense = _pick(seed_accounts, AccountType.EXPENSE)
    asset = _pick(seed_accounts, AccountType.ASSET)
    for when, inc, exp in entries:
        if inc:
            _post(db, asset, income, inc, when)
        if exp:
            _post(db, expense, asset, exp, when)


def _use(client, rule):
    r = client.put("/api/settings", json=rule)
    assert r.status_code == 200, r.text


# ── the dashboard on 13 four-week periods ────────────────────────────────

TODAY_13 = D(2026, 6, 20)  # Period 7 of FY2026: June 14 - July 11, 2026

ENTRIES_13 = [
    (D(2025, 12, 27), 999, 0),  # FY2025's last day: not this year
    (D(2025, 12, 28), 100, 10),  # Period 1's first day
    (D(2026, 2, 1), 200, 0),  # Period 2
    (D(2026, 6, 13), 300, 50),  # Period 6's last day
    (D(2026, 6, 14), 400, 25),  # Period 7's first day
    (D(2026, 6, 25), 7000, 0),  # Period 7, after today
    (D(2025, 6, 20), 80, 5),  # FY2025's Period 7 (June 15 - July 12, 2025)
]


@pytest.fixture()
def books_13(client, db_session, seed_accounts, monkeypatch):
    _freeze(monkeypatch, TODAY_13)
    _use(client, P13_RULE)
    _books(db_session, seed_accounts, ENTRIES_13)
    return db_session


def test_profit_card_trend_is_one_point_per_period_adding_to_the_total(books_13):
    from app.services import dashboard_widgets as dw

    data = dw.pnl_ytd(books_13)
    assert data["unit"] == "period"
    assert data["year"] == "FY2026"
    points = data["months"]
    assert [p["month"] for p in points] == [f"P{n}" for n in range(1, 8)]
    assert points[0]["label"] == "Period 1, FY2026"
    assert points[0]["start"] == "2025-12-28"
    assert points[-1]["label"] == "Period 7, FY2026"
    assert sum(p["net"] for p in points) == pytest.approx(data["net"])
    assert points[-1]["cumulative"] == pytest.approx(data["net"])
    # 100-10 + 200 + 300-50 + 400-25: the entry after today is not yet in
    assert data["net"] == pytest.approx(915)
    assert [p["net"] for p in points] == pytest.approx([90, 200, 0, 0, 0, 250, 375])


def test_this_period_against_last_and_the_same_period_last_year(books_13):
    from app.services import dashboard_widgets as dw

    data = dw.pnl_month(books_13)
    assert data["unit"] == "period"
    cur, prev, ago = (
        data["this_period"],
        data["last_period"],
        data["same_period_last_year"],
    )
    assert (cur["label"], cur["start"], cur["end"]) == (
        "Period 7, FY2026",
        "2026-06-14",
        "2026-07-11",
    )
    assert (prev["label"], prev["start"], prev["end"]) == (
        "Period 6, FY2026",
        "2026-05-17",
        "2026-06-13",
    )
    assert (ago["label"], ago["start"], ago["end"]) == (
        "Period 7, FY2025",
        "2025-06-15",
        "2025-07-12",
    )
    # the whole period, as the month card counts its whole month
    assert cur["net"] == pytest.approx(7375)
    assert prev["net"] == pytest.approx(250)
    assert ago["net"] == pytest.approx(75)
    assert data["net_change"] == pytest.approx(7125)
    assert data["net_change_from_last_year"] == pytest.approx(7300)
    assert "this_month" not in data


def test_revenue_and_balance_trends_run_a_year_of_periods(books_13):
    from app.services import dashboard_widgets as dw

    rev = dw.monthly_revenue(books_13)
    assert rev["unit"] == "period"
    labels = [p["label"] for p in rev["months"]]
    assert len(labels) == 13
    assert labels[0] == "Period 8, FY2025" and labels[-1] == "Period 7, FY2026"
    by = {p["label"]: p["amount"] for p in rev["months"]}
    assert by["Period 7, FY2026"] == pytest.approx(7400)
    assert by["Period 1, FY2026"] == pytest.approx(100)
    assert by["Period 13, FY2025"] == pytest.approx(999)

    bs = dw.balance_sheet_trend(books_13)
    assert bs["unit"] == "period"
    assert len(bs["months"]) == 13
    assert bs["months"][-1]["as_of"] == "2026-06-20"  # this period to today
    assert bs["months"][-2]["as_of"] == "2026-06-13"
    for p in bs["months"]:
        assert p["assets"] == pytest.approx(p["liabilities"] + p["equity"])


def test_the_card_catalog_says_period(client, monkeypatch):
    _freeze(monkeypatch, TODAY_13)
    before = {
        w["id"]: w for w in client.get("/api/dashboard/widgets").json()["widgets"]
    }
    assert before["pnl_month"]["title"] == "P&L: This Month vs Last"
    assert before["monthly_revenue"]["title"] == "Monthly Revenue"
    _use(client, P13_RULE)
    after = {w["id"]: w for w in client.get("/api/dashboard/widgets").json()["widgets"]}
    assert after["pnl_month"]["title"] == "P&L: This Period vs Last"
    assert "same period last year" in after["pnl_month"]["description"]
    assert after["monthly_revenue"]["title"] == "Revenue by Period"
    assert "period end" in after["balance_sheet_trend"]["description"]
    assert "by period" in after["pnl_ytd"]["description"]
    # Weekly Revenue stays on the calendar month's weeks
    assert after["weekly_revenue"] == before["weekly_revenue"]


# ── 4-4-5 in a 53-week year ──────────────────────────────────────────────

TODAY_53 = D(2022, 12, 30)  # FY2022 (53 weeks): Period 12 is Nov 20 - Dec 31


@pytest.fixture()
def books_445(client, db_session, seed_accounts, monkeypatch):
    _freeze(monkeypatch, TODAY_53)
    _use(client, Q445_RULE)
    _books(
        db_session,
        seed_accounts,
        [
            (D(2021, 12, 26), 100, 0),  # FY2022's first day
            (D(2022, 3, 26), 50, 20),  # Period 3's last day (5 weeks)
            (D(2022, 11, 20), 500, 0),  # Period 12's first day
            (D(2022, 12, 31), 40, 0),  # the 53rd week, after today
            (D(2021, 12, 1), 60, 0),  # FY2021's Period 12
        ],
    )
    return db_session


def test_a_53_week_445_year(books_445):
    from app.services import dashboard_widgets as dw

    ytd = dw.pnl_ytd(books_445)
    assert ytd["year"] == "FY2022"
    points = ytd["months"]
    assert len(points) == 12
    assert points[-1]["label"] == "Period 12, FY2022"
    assert points[-1]["start"] == "2022-11-20"
    assert points[-1]["end"] == "2022-12-31"  # six weeks: the 53rd is in it
    assert sum(p["net"] for p in points) == pytest.approx(ytd["net"])
    assert ytd["net"] == pytest.approx(630)

    month = dw.pnl_month(books_445)
    assert month["this_period"]["net"] == pytest.approx(540)
    ago = month["same_period_last_year"]
    assert ago["label"] == "Period 12, FY2021"
    assert (ago["start"], ago["end"]) == ("2021-11-21", "2021-12-25")
    assert ago["net"] == pytest.approx(60)
    assert month["last_period"]["label"] == "Period 11, FY2022"

    rev = dw.monthly_revenue(books_445)
    assert len(rev["months"]) == 12
    assert rev["months"][0]["label"] == "Period 1, FY2022"


# ── analytics ────────────────────────────────────────────────────────────


def test_analytics_offers_the_fiscal_period_and_quarter(
    client, db_session, seed_accounts, monkeypatch
):
    _freeze(monkeypatch, TODAY_13)
    _use(client, Q445_RULE)
    _books(db_session, seed_accounts, [(D(2026, 6, 14), 400, 0)])
    data = client.get("/api/analytics/dashboard").json()
    # FY2026 4-4-5: Q2 is March 29 - June 27, its Period 6 May 24 - June 27
    assert data["period"] == {
        "name": "period",
        "start": "2026-05-24",
        "end": "2026-06-20",
    }
    q = client.get("/api/analytics/dashboard?period=fiscal_quarter").json()
    assert q["period"] == {
        "name": "fiscal_quarter",
        "start": "2026-03-29",
        "end": "2026-06-20",
    }
    y = client.get("/api/analytics/dashboard?period=year").json()
    assert y["period"]["start"] == "2025-12-28"
    # the calendar month stays what it says
    m = client.get("/api/analytics/dashboard?period=month").json()
    assert m["period"]["start"] == "2026-06-01"
    assert data["revenue_trend_unit"] == "period"
    trend = data["revenue_trend"]
    assert len(trend) == 12
    assert list(trend)[-1] == "Period 6, FY2026"
    assert trend["Period 6, FY2026"] == pytest.approx(400)


def test_a_fiscal_quarter_on_13_periods_is_refused_in_a_sentence(client, monkeypatch):
    _freeze(monkeypatch, TODAY_13)
    _use(client, P13_RULE)
    r = client.get("/api/analytics/dashboard?period=fiscal_quarter")
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "A fiscal quarter does not apply: this company's fiscal year is 13 "
        "four-week periods, which has no quarters. Choose period to date or "
        "year to date instead."
    )
    ok = client.get("/api/analytics/dashboard?period=period").json()
    assert ok["period"]["start"] == "2026-06-14"
    assert len(ok["revenue_trend"]) == 13


def test_the_ai_brief_names_the_trend_by_period():
    from app.services.ai_service import build_insights_prompt

    snap = {
        "revenue_trend": {"Period 6, FY2026": 10.0},
        "revenue_trend_unit": "period",
        "period": {
            "name": "fiscal_quarter",
            "start": "2026-03-29",
            "end": "2026-06-20",
        },
    }
    text = build_insights_prompt(snap, "Larkspur Diner")
    assert "RECENT REVENUE TREND (last 6 periods)" in text
    assert "FISCAL QUARTER (2026-03-29" in text
    assert "Period 6, FY2026: $10" in text
    months = build_insights_prompt(
        {"revenue_trend": {"2026-06": 10.0}, "period": {"name": "month"}}, ""
    )
    assert "RECENT REVENUE TREND (last 6 months)" in months


# ── the statements' words ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "cal, start, end, words",
    [
        # a period
        (
            P13,
            D(2026, 5, 17),
            D(2026, 6, 13),
            "the four weeks ended June 13, 2026 (Period 6, FY2026)",
        ),
        # a fiscal quarter
        (
            Q445,
            D(2025, 12, 28),
            D(2026, 3, 28),
            "the thirteen weeks ended March 28, 2026 (Quarter 1, FY2026)",
        ),
        # a 52-week year
        (
            P13,
            D(2025, 12, 28),
            D(2026, 12, 26),
            "the 52 weeks ended December 26, 2026 (FY2026)",
        ),
        # a 53-week year
        (
            Q445,
            D(2021, 12, 26),
            D(2022, 12, 31),
            "the 53 weeks ended December 31, 2022 (FY2022)",
        ),
        # the period and the quarter holding the 53rd week
        (
            Q445,
            D(2022, 11, 20),
            D(2022, 12, 31),
            "the six weeks ended December 31, 2022 (Period 12, FY2022)",
        ),
        (
            Q445,
            D(2022, 9, 25),
            D(2022, 12, 31),
            "the fourteen weeks ended December 31, 2022 (Quarter 4, FY2022)",
        ),
        # a 4-4-5 five-week period
        (
            Q445,
            D(2026, 2, 22),
            D(2026, 3, 28),
            "the five weeks ended March 28, 2026 (Period 3, FY2026)",
        ),
    ],
)
def test_a_whole_period_quarter_or_year_in_words(cal, start, end, words):
    assert sp.fiscal_range_words(cal, start, end) == words
    assert sp.cover_period(start, end, cal) == f"For {words}"
    phrase = sp.statements_phrase(
        [("Balance Sheet", "position"), ("Profit & Loss", "period")], start, end, cal
    )
    assert phrase.endswith(f"the related Profit & Loss for {words}")


@pytest.mark.parametrize(
    "cal, start, end",
    [
        (P13, D(2026, 5, 17), D(2026, 6, 12)),  # a period less a day
        (P13, D(2025, 12, 28), D(2026, 6, 13)),  # six periods
        (P13, D(2025, 12, 28), D(2026, 3, 21)),  # 13 weeks: no quarters here
        (Q445, D(2026, 1, 1), D(2026, 1, 31)),  # a calendar month
        (Q445, D(2026, 12, 20), D(2027, 1, 16)),  # across a year end
        (fc.FiscalCalendar(), D(2026, 1, 1), D(2026, 1, 31)),  # months
        (fc.FiscalCalendar(), D(2026, 1, 1), D(2026, 12, 31)),
        (None, D(2025, 12, 28), D(2026, 12, 26)),
    ],
)
def test_any_other_range_keeps_todays_words(cal, start, end):
    assert sp.fiscal_range_words(cal, start, end) is None
    assert sp.cover_period(start, end, cal) == sp.period_words(start, end)
    phrase = sp.statements_phrase([("Profit & Loss", "period")], start, end, cal)
    assert phrase == f"the Profit & Loss for the period {sp.period_words(start, end)}"


def test_months_wording_is_as_before():
    start, end = D(2026, 1, 1), D(2026, 12, 31)
    assert sp.cover_period(start, end) == "January 1, 2026 through December 31, 2026"
    assert sp.statements_phrase(
        [("Balance Sheet", "position"), ("Profit & Loss", "period")], start, end
    ) == (
        "the Balance Sheet as of December 31, 2026, and the related Profit & "
        "Loss for the period January 1, 2026 through December 31, 2026"
    )


# ── a company on months sees no change ───────────────────────────────────


def test_a_months_company_sees_the_month_cards_as_before(
    client, db_session, seed_accounts, monkeypatch
):
    from app.services import dashboard_widgets as dw

    _freeze(monkeypatch, TODAY_13)
    _books(db_session, seed_accounts, ENTRIES_13)

    month = dw.pnl_month(db_session)
    assert set(month) == {"this_month", "last_month", "net_change"}
    assert month["this_month"]["label"] == "June 2026"
    assert month["last_month"]["label"] == "May 2026"
    assert set(month["this_month"]) == {"label", "income", "expenses", "net"}

    ytd = dw.pnl_ytd(db_session)
    assert set(ytd) == {"year", "income", "expenses", "net", "months"}
    assert ytd["year"] == "2026"
    assert [p["month"] for p in ytd["months"]] == [
        "Jan",
        "Feb",
        "Mar",
        "Apr",
        "May",
        "Jun",
    ]
    assert set(ytd["months"][0]) == {"month", "net", "cumulative"}

    rev = dw.monthly_revenue(db_session)
    assert set(rev) == {"months"}
    assert rev["months"][-1] == {"month": "Jun", "year": 2026, "amount": 7700.0}
    assert len(rev["months"]) == 12

    bs = dw.balance_sheet_trend(db_session)
    assert set(bs) == {"months", "as_of"}
    assert set(bs["months"][-1]) == {
        "month",
        "year",
        "as_of",
        "assets",
        "liabilities",
        "equity",
    }
    assert bs["months"][-1]["as_of"] == "2026-06-20"

    data = client.get("/api/analytics/dashboard").json()
    assert data["period"] == {
        "name": "month",
        "start": "2026-06-01",
        "end": "2026-06-20",
    }
    assert "revenue_trend_unit" not in data
    assert list(data["revenue_trend"])[-1] == "2026-06"
    # the period names are not month-calendar choices: read as before
    other = client.get("/api/analytics/dashboard?period=fiscal_quarter").json()
    assert other["period"]["name"] == "month"


def test_the_analytics_print_page_heads_its_trend_by_period(monkeypatch):
    """The page the analytics PDF is made from (the HTML only, no PDF)."""
    from app.services import pdf_service

    monkeypatch.setattr(pdf_service, "render_pdf", lambda html: html)
    base = {
        "totals": {},
        "revenue_by_customer": {},
        "expenses_by_category": {},
        "ar_aging": {},
        "ap_aging": {},
        "cash_forecast": [],
        "customer_profit": [],
    }
    period = {"name": "fiscal_quarter", "start": "2026-03-29", "end": "2026-06-20"}
    html = pdf_service.generate_analytics_pdf(
        {
            **base,
            "revenue_trend": {"Period 5, FY2026": 1.0, "Period 6, FY2026": 2.0},
            "revenue_trend_unit": "period",
        },
        period,
        {},
    )
    assert "Revenue Trend — Last 2 Periods" in html
    assert "<th>Period</th>" in html and "Period 6, FY2026" in html
    assert "FISCAL QUARTER" in html
    months = pdf_service.generate_analytics_pdf(
        {**base, "revenue_trend": {"2026-06": 1.0}},
        {"name": "month", "start": "2026-06-01", "end": "2026-06-20"},
        {},
    )
    assert "Revenue Trend — Last 12 Months" in months
    assert "<th>Month</th>" in months
