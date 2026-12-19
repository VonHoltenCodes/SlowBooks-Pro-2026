"""The Weekly Revenue card: this month's income by Sunday-to-Saturday week.

Monthly Revenue answers "how was the month"; a practice paid as it goes
wants "how was this week" without running a P&L per week. The card reads
income exactly as Monthly Revenue does, one date range per week, the weeks
clipped to the month, income dated later than today included, so a month's
weeks add up to its Monthly figure. A nonprofit reads its title in its own
words and a contractor gets the WIP caption, as on Monthly Revenue.
GET /api/dashboard/weekly-revenue?month=YYYY-MM gives any month's weeks."""

from datetime import date

import pytest

from app.services import dashboard_widgets as dw
from tests.test_dashboard_charts import (
    _income_and_asset_account_ids,
    _post_journal_credit,
)


@pytest.mark.parametrize(
    "year, month, first, last",
    [
        # Dec 2026 starts on a Tuesday and ends on a Thursday
        (2026, 12, ("2026-12-01", "2026-12-05"), ("2026-12-27", "2026-12-31")),
        # Nov 2026 starts on a Sunday and ends on a Monday
        (2026, 11, ("2026-11-01", "2026-11-07"), ("2026-11-29", "2026-11-30")),
        # Feb 2026 is exactly four Sunday-to-Saturday weeks
        (2026, 2, ("2026-02-01", "2026-02-07"), ("2026-02-22", "2026-02-28")),
        # a month ending on a Sunday ends on a one-day week (May 2026)
        (2026, 5, ("2026-05-01", "2026-05-02"), ("2026-05-31", "2026-05-31")),
    ],
)
def test_the_weeks_are_clipped_to_the_month(year, month, first, last):
    weeks = [(s.isoformat(), e.isoformat()) for s, e in dw.week_buckets(year, month)]
    assert weeks[0] == first and weeks[-1] == last


def test_the_weeks_cover_every_day_once():
    for year in (2025, 2026, 2027, 2028):
        for month in range(1, 13):
            weeks = dw.week_buckets(year, month)
            days = sum((e - s).days + 1 for s, e in weeks)
            assert days == dw._month_bounds(year, month)[1].day
            for (_, end), (start, _) in zip(weeks, weeks[1:]):
                assert end.weekday() == 5 and (start - end).days == 1  # Sat, Sun


def test_a_months_weeks_add_up_to_its_month(db_session, seed_accounts):
    income_id, asset_id = _income_and_asset_account_ids(seed_accounts)
    for day, amount in ((1, "100.00"), (7, "40.00"), (8, "15.50"), (31, "9.99")):
        _post_journal_credit(
            db_session,
            income_account_id=income_id,
            amount=amount,
            when=date(2026, 12, day),
            contra_account_id=asset_id,
        )
    data = dw.weekly_revenue(db_session, 2026, 12, today=date(2027, 1, 15))
    assert [w["amount"] for w in data["weeks"]] == [100.0, 55.5, 0.0, 0.0, 9.99]
    assert data["total"] == 165.49
    month = dw._revenue_between(db_session, date(2026, 12, 1), date(2026, 12, 31))
    assert float(month) == data["total"]


def test_income_dated_ahead_counts_in_its_week_as_in_its_month(
    db_session, seed_accounts
):
    """Monthly Revenue counts every posting dated in the month, one dated
    later than today included; a week not yet begun counts it the same, so
    the weeks still add up to the month."""
    income_id, asset_id = _income_and_asset_account_ids(seed_accounts)
    for day, amount in ((3, "25.00"), (20, "80.00")):
        _post_journal_credit(
            db_session,
            income_account_id=income_id,
            amount=amount,
            when=date(2026, 12, day),
            contra_account_id=asset_id,
        )
    data = dw.weekly_revenue(db_session, 2026, 12, today=date(2026, 12, 9))
    assert [w["current"] for w in data["weeks"]] == [False, True, False, False, False]
    assert [w["future"] for w in data["weeks"]] == [False, False, True, True, True]
    assert [w["amount"] for w in data["weeks"]] == [25.0, 0.0, 0.0, 80.0, 0.0]
    month = dw._revenue_between(db_session, date(2026, 12, 1), date(2026, 12, 31))
    assert data["total"] == float(month) == 105.0


def test_this_months_weeks_match_the_monthly_revenue_card(db_session, seed_accounts):
    """The two cards side by side on today's dashboard: this month's weeks
    add up to Monthly Revenue's bar for this month, with income posted
    today and on the month's last day (later than today on any day but
    that one)."""
    income_id, asset_id = _income_and_asset_account_ids(seed_accounts)
    today = date.today()
    last = dw._month_bounds(today.year, today.month)[1]
    for when, amount in ((today, "12.34"), (last, "56.78")):
        _post_journal_credit(
            db_session,
            income_account_id=income_id,
            amount=amount,
            when=when,
            contra_account_id=asset_id,
        )
    weekly = dw.weekly_revenue(db_session)
    monthly = dw.monthly_revenue(db_session)["months"][-1]
    assert (weekly["year"], weekly["month_name"]) == (monthly["year"], monthly["month"])
    assert weekly["total"] == monthly["amount"] == 69.12


def test_the_card_sits_beside_monthly_revenue():
    assert "weekly_revenue" in dw.WIDGETS
    for layout in (
        dw.DEFAULT_LAYOUT,
        dw.NONPROFIT_DEFAULT_LAYOUT,
        dw.CONSTRUCTION_DEFAULT_LAYOUT,
    ):
        i = layout.index("monthly_revenue")
        assert layout[i + 1] == "weekly_revenue"


def test_the_card_and_the_endpoint(client):
    r = client.get("/api/dashboard/data?ids=weekly_revenue")
    assert r.status_code == 200, r.text
    weeks = r.json()["weekly_revenue"]["weeks"]
    assert weeks and weeks[0]["start"].endswith("-01")
    r = client.get("/api/dashboard/weekly-revenue?month=2026-11")
    assert r.status_code == 200, r.text
    assert [w["label"] for w in r.json()["weeks"]] == [
        "11/1-11/7",
        "11/8-11/14",
        "11/15-11/21",
        "11/22-11/28",
        "11/29-11/30",
    ]
    for bad in ("2026-13", "2026-1", "Nov", "0000-01"):
        r = client.get(f"/api/dashboard/weekly-revenue?month={bad}")
        assert r.status_code == 422, bad


def test_a_nonprofit_reads_the_title_in_its_words_as_monthly_revenue(client):
    r = client.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text
    titles = {
        w["id"]: w["title"]
        for w in client.get("/api/dashboard/widgets").json()["widgets"]
    }
    assert titles["monthly_revenue"] == "Monthly Revenue & Support"
    assert titles["weekly_revenue"] == "Weekly Revenue & Support"


def test_a_business_keeps_the_plain_title_and_no_caption(client):
    titles = {
        w["id"]: w["title"]
        for w in client.get("/api/dashboard/widgets").json()["widgets"]
    }
    assert titles["weekly_revenue"] == "Weekly Revenue"
    data = client.get("/api/dashboard/data?ids=weekly_revenue,monthly_revenue").json()
    assert "note" not in data["weekly_revenue"]
    assert "note" not in data["monthly_revenue"]


def test_a_contractor_gets_the_wip_caption_as_monthly_revenue_does(client):
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text
    data = client.get("/api/dashboard/data?ids=weekly_revenue,monthly_revenue").json()
    assert data["monthly_revenue"]["note"] == dw.MONTHLY_REVENUE_WIP_NOTE
    assert data["weekly_revenue"]["note"] == dw.WEEKLY_REVENUE_WIP_NOTE
    assert dw.WEEKLY_REVENUE_WIP_NOTE == dw.MONTHLY_REVENUE_WIP_NOTE.replace(
        "by month", "by week"
    )
    r = client.get("/api/dashboard/weekly-revenue?month=2026-11")
    assert r.json()["note"] == dw.WEEKLY_REVENUE_WIP_NOTE
