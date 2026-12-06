"""The Weekly Revenue card: this month's income by Sunday-to-Saturday week.

Monthly Revenue answers "how was the month"; a practice paid as it goes
wants "how was this week" without running a P&L per week. The card reads
income exactly as Monthly Revenue does, one date range per week, the weeks
clipped to the month, so a month's weeks add up to its Monthly figure.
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


def test_the_current_week_is_to_date_and_later_weeks_read_zero(
    db_session, seed_accounts
):
    income_id, asset_id = _income_and_asset_account_ids(seed_accounts)
    _post_journal_credit(
        db_session,
        income_account_id=income_id,
        amount="80.00",
        when=date(2026, 12, 20),
        contra_account_id=asset_id,
    )
    data = dw.weekly_revenue(db_session, 2026, 12, today=date(2026, 12, 9))
    assert [w["current"] for w in data["weeks"]] == [False, True, False, False, False]
    assert [w["future"] for w in data["weeks"]] == [False, False, True, True, True]
    assert data["weeks"][3]["amount"] == 0.0  # posted ahead, not counted yet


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
