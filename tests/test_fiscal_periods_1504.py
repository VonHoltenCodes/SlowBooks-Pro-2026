"""The fiscal calendar (#1504, parts 1 and 3): months, or a 52/53-week year
in 13 four-week periods or 12 periods of 4-4-5 / 4-5-4 / 5-4-4.

Covers the pure calendar (app/services/fiscal_calendar.py) with dates worked
out by hand, the months calendar answering exactly as before, the settings'
validation and the no-switching rule through the API, and report defaults,
the dashboard's profit card and nonprofit year to date following a period
year. tests/fixtures/fiscal_periods_1504.json is the table the browser's
mirror (tests/js/fiscal_calendar_1504.test.cjs) is pinned to as well.
"""

import json
from datetime import date
from pathlib import Path

import pytest

from app.services import fiscal_calendar as fc
from app.services.fiscal_year import _fy_bounds, _fy_start, fiscal_year_label

D = date
P13 = fc.FiscalCalendar(scheme="periods_13", end_weekday=5, end_month=12)
P13_NEAR = fc.FiscalCalendar(
    scheme="periods_13", end_weekday=5, end_month=12, end_rule="nearest"
)


def _frozen_date(frozen: date):
    class _Frozen(date):
        @classmethod
        def today(cls):
            return cls(frozen.year, frozen.month, frozen.day)

    return _Frozen


# ── the year end rules ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "on, start, end, weeks",
    [
        # the last Saturday of December
        (D(2021, 6, 1), D(2020, 12, 27), D(2021, 12, 25), 52),
        (D(2022, 6, 1), D(2021, 12, 26), D(2022, 12, 31), 53),
        (D(2023, 1, 1), D(2023, 1, 1), D(2023, 12, 30), 52),
        (D(2026, 12, 13), D(2025, 12, 28), D(2026, 12, 26), 52),
        (D(2026, 12, 27), D(2026, 12, 27), D(2027, 12, 25), 52),
        (D(2028, 12, 30), D(2027, 12, 26), D(2028, 12, 30), 53),
    ],
)
def test_last_saturday_of_december(on, start, end, weeks):
    assert fc.year_bounds(P13, on) == (start, end)
    assert fc.year_weeks(P13, on) == weeks
    assert end.weekday() == 5


@pytest.mark.parametrize(
    "on, start, end, weeks",
    [
        # the Saturday nearest December 31: may fall in January
        (D(2020, 6, 1), D(2019, 12, 29), D(2021, 1, 2), 53),
        (D(2021, 1, 2), D(2019, 12, 29), D(2021, 1, 2), 53),
        (D(2021, 1, 3), D(2021, 1, 3), D(2022, 1, 1), 52),
        (D(2025, 12, 30), D(2024, 12, 29), D(2026, 1, 3), 53),
        (D(2026, 1, 4), D(2026, 1, 4), D(2027, 1, 2), 52),
    ],
)
def test_saturday_nearest_the_end_of_december(on, start, end, weeks):
    assert fc.year_bounds(P13_NEAR, on) == (start, end)
    assert fc.year_weeks(P13_NEAR, on) == weeks


def test_a_year_ending_in_january_is_named_for_its_year_end_month():
    s, e = fc.year_bounds(P13_NEAR, D(2025, 6, 1))
    assert e == D(2026, 1, 3)
    assert fc.year_label(s, e) == "FY2025"
    assert fiscal_year_label(s, e) == "FY2025"
    s, e = fc.year_bounds(P13, D(2026, 6, 1))
    assert fc.year_label(s, e) == "FY2026"


def test_years_are_364_or_371_days_and_follow_each_other():
    for cal in (P13, P13_NEAR, fc.FiscalCalendar(scheme="445", end_month=6)):
        s, e = fc.year_bounds(cal, D(2015, 3, 1))
        for _ in range(20):
            assert (e - s).days + 1 in (364, 371)
            ns, ne = fc.year_bounds(cal, e + (D(2000, 1, 2) - D(2000, 1, 1)))
            assert ns == e + (D(2000, 1, 2) - D(2000, 1, 1))
            s, e = ns, ne


# ── periods ──────────────────────────────────────────────────────────────


def test_thirteen_four_week_periods_in_a_52_week_year():
    ps = fc.periods(P13, D(2026, 12, 13))
    assert len(ps) == 13
    assert all(p.weeks == 4 and (p.end - p.start).days == 27 for p in ps)
    assert all(p.quarter is None for p in ps)
    assert ps[0].start == D(2025, 12, 28)
    assert ps[0].end == D(2026, 1, 24)
    assert ps[1].start == D(2026, 1, 25)
    assert ps[-1].end == D(2026, 12, 26)
    assert ps[6].label == "Period 7, FY2026"
    assert fc.quarters(P13, D(2026, 12, 13)) is None


def test_the_53rd_week_goes_to_the_last_period_by_default():
    ps = fc.periods(P13, D(2022, 6, 1))
    assert [p.weeks for p in ps] == [4] * 12 + [5]
    assert ps[-1].start == D(2022, 11, 27)
    assert ps[-1].end == D(2022, 12, 31)


def test_the_53rd_week_goes_to_a_named_period():
    cal = fc.FiscalCalendar(scheme="periods_13", end_weekday=5, extra_week_period=4)
    ps = fc.periods(cal, D(2022, 6, 1))
    assert [p.weeks for p in ps] == [4, 4, 4, 5] + [4] * 9
    assert ps[3].start == D(2022, 3, 20)
    assert ps[3].end == D(2022, 4, 23)
    assert ps[4].start == D(2022, 4, 24)
    assert ps[-1].end == D(2022, 12, 31)
    # a 52-week year has no extra week anywhere
    assert [p.weeks for p in fc.periods(cal, D(2023, 6, 1))] == [4] * 13


def test_quarter_schemes_have_twelve_periods_in_four_quarters():
    for scheme, first in (("445", [4, 4, 5]), ("454", [4, 5, 4]), ("544", [5, 4, 4])):
        cal = fc.FiscalCalendar(scheme=scheme, end_weekday=6, end_month=6)
        ps = fc.periods(cal, D(2026, 12, 13))
        assert len(ps) == 12 == cal.period_count
        assert [p.weeks for p in ps[:3]] == first
        assert [p.quarter for p in ps] == [1, 1, 1, 2, 2, 2, 3, 3, 3, 4, 4, 4]
        qs = fc.quarters(cal, D(2026, 12, 13))
        assert [(q[2] - q[1]).days + 1 for q in qs] == [91] * 4


def test_a_53_week_quarter_scheme_lengthens_the_named_period_and_its_quarter():
    # the Sunday nearest June 30, period 2 taking the 53rd week, in the
    # first 53-week year after 2020
    cal = fc.FiscalCalendar(
        scheme="445",
        end_weekday=6,
        end_month=6,
        end_rule="nearest",
        extra_week_period=2,
    )
    on = next(
        D(y, 1, 15) for y in range(2020, 2040) if fc.year_weeks(cal, D(y, 1, 15)) == 53
    )
    ps = fc.periods(cal, on)
    assert [p.weeks for p in ps[:3]] == [4, 5, 5]
    qs = fc.quarters(cal, on)
    assert (qs[0][2] - qs[0][1]).days + 1 == 98
    assert [(q[2] - q[1]).days + 1 for q in qs[1:]] == [91] * 3


def test_period_of_first_and_last_day():
    p = fc.period_of(P13, D(2026, 1, 24))
    assert (p.number, p.start, p.end) == (1, D(2025, 12, 28), D(2026, 1, 24))
    p = fc.period_of(P13, D(2026, 1, 25))
    assert (p.number, p.start) == (2, D(2026, 1, 25))
    p = fc.period_of(P13, D(2025, 12, 28))
    assert p.number == 1 and p.year_start == D(2025, 12, 28)


def test_period_to_date_and_year_to_date():
    assert fc.period_to_date(P13, D(2026, 2, 3)) == (D(2026, 1, 25), D(2026, 2, 3))
    assert fc.year_to_date(P13, D(2026, 2, 3)) == (D(2025, 12, 28), D(2026, 2, 3))


def test_previous_period_crosses_the_year_end():
    p = fc.previous_period(P13, D(2026, 1, 1))
    assert p.number == 13
    assert (p.start, p.end) == (D(2025, 11, 30), D(2025, 12, 27))


def test_same_period_prior_year_across_a_53_week_year():
    # FY2023's period 13 against FY2022's period 13, which had the 53rd week
    p = fc.same_period_prior_year(P13, D(2023, 12, 30))
    assert p.number == 13
    assert (p.start, p.end, p.weeks) == (D(2022, 11, 27), D(2022, 12, 31), 5)
    # FY2023's period 1 against FY2022's period 1
    p = fc.same_period_prior_year(P13, D(2023, 1, 1))
    assert (p.number, p.start, p.end) == (1, D(2021, 12, 26), D(2022, 1, 22))


def test_describe_year_in_words():
    assert fc.describe_year(P13, D(2026, 12, 13)) == (
        "Fiscal year FY2026 runs from Sunday, December 28, 2025 through "
        "Saturday, December 26, 2026: 52 weeks in 13 four-week periods."
    )
    assert fc.describe_year(P13, D(2022, 6, 1)).endswith(
        "53 weeks in 13 four-week periods. Period 13 has the 53rd week."
    )


# ── months: exactly as before ────────────────────────────────────────────


def test_months_calendar_answers_as_before():
    july = fc.FiscalCalendar(start_month=7)
    assert _fy_start(7, D(2026, 10, 23)) == D(2026, 7, 1)
    assert _fy_start(7, D(2026, 3, 1)) == D(2025, 7, 1)
    assert _fy_bounds(7, D(2026, 10, 23)) == (D(2026, 7, 1), D(2027, 6, 30))
    assert _fy_bounds(1, D(2026, 10, 23)) == (D(2026, 1, 1), D(2026, 12, 31))
    assert fiscal_year_label(D(2026, 7, 1), D(2027, 6, 30)) == "FY2027"
    assert fiscal_year_label(D(2026, 1, 1), D(2026, 12, 31)) == "2026"
    assert fiscal_year_label(D(2024, 1, 1), D(2024, 12, 31)) == "2024"
    assert fc.year_weeks(july, D(2026, 10, 23)) is None
    ps = fc.periods(july, D(2026, 10, 23))
    assert len(ps) == 12
    assert (ps[0].start, ps[0].end, ps[0].name) == (
        D(2026, 7, 1),
        D(2026, 7, 31),
        "Jul 2026",
    )
    assert ps[7].end == D(2027, 2, 28)
    assert [q[1] for q in fc.quarters(july, D(2026, 10, 23))] == [
        D(2026, 7, 1),
        D(2026, 10, 1),
        D(2027, 1, 1),
        D(2027, 4, 1),
    ]
    assert fc.describe_year(july, D(2026, 10, 23)) == (
        "Fiscal year FY2027 runs from Wednesday, July 1, 2026 through "
        "Wednesday, June 30, 2027."
    )


def test_unknown_or_missing_settings_read_as_months():
    assert fc.from_settings({}) == fc.FiscalCalendar()
    assert fc.from_settings({"fiscal_calendar": "banana"}).scheme == "months"
    cal = fc.from_settings({"fiscal_calendar": "445", "fiscal_extra_week_period": "13"})
    assert cal.extra_week_period is None  # no period 13 in a 12-period year


def test_the_shared_table_the_browser_is_pinned_to():
    path = Path(__file__).parent / "fixtures" / "fiscal_periods_1504.json"
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    assert any(c["weeks"] == 53 for c in cases)
    for c in cases:
        cal = fc.from_settings(c["settings"])
        on = D.fromisoformat(c["on"])
        s, e = fc.year_bounds(cal, on)
        assert (s.isoformat(), e.isoformat()) == (c["start"], c["end"]), c
        assert fc.year_weeks(cal, on) == c["weeks"], c
        assert fc.year_label(s, e) == c["label"], c
        assert fc.describe_year(cal, on) == c["sentence"], c


# ── the settings ─────────────────────────────────────────────────────────

PERIOD_RULE = {
    "fiscal_calendar": "periods_13",
    "fiscal_year_end_weekday": "saturday",
    "fiscal_year_end_month": "12",
    "fiscal_year_end_rule": "last",
    "fiscal_extra_week_period": "last",
}


def test_defaults_are_months(client):
    s = client.get("/api/settings").json()
    assert s["fiscal_calendar"] == "months"
    assert s["fiscal_extra_week_period"] == "last"
    info = s["fiscal_calendar_info"]
    assert info["scheme"] == "months" and info["is_weeks"] is False
    assert len(info["this_year"]["periods"]) == 12


def test_bad_values_are_refused_in_sentences(client):
    for key, bad, words in (
        ("fiscal_calendar", "4-4-4", "The fiscal calendar must be"),
        ("fiscal_year_end_weekday", "funday", "must be a day of the week"),
        ("fiscal_year_end_month", "13", "must be a month, 1 to 12"),
        ("fiscal_year_end_rule", "first", "(last) or on the one nearest"),
        ("fiscal_extra_week_period", "14", "the last period or a period number"),
    ):
        r = client.put("/api/settings", json={key: bad})
        assert r.status_code == 422, key
        assert words in r.json()["detail"], r.text
        assert "Nothing was saved." in r.json()["detail"]
    assert client.get("/api/settings").json()["fiscal_calendar"] == "months"


def test_a_named_53rd_week_period_must_be_in_the_scheme(client):
    r = client.put(
        "/api/settings",
        json={
            **PERIOD_RULE,
            "fiscal_calendar": "445",
            "fiscal_extra_week_period": "13",
        },
    )
    assert r.status_code == 422
    assert "one of the year's 12 periods, 1 to 12" in r.json()["detail"]
    assert client.get("/api/settings").json()["fiscal_calendar"] == "months"


def test_on_months_the_start_month_and_rule_stay_editable(client):
    for body in (
        {"fiscal_year_start_month": "7"},
        {"fiscal_year_start_month": "1"},
        {"fiscal_year_end_weekday": "sunday", "fiscal_year_end_rule": "nearest"},
        {"fiscal_year_end_weekday": "saturday", "fiscal_year_end_rule": "last"},
    ):
        assert client.put("/api/settings", json=body).status_code == 200, body


def test_the_one_move_from_months_round_trips(client):
    r = client.put(
        "/api/settings", json={**PERIOD_RULE, "fiscal_extra_week_period": "4"}
    )
    assert r.status_code == 200, r.text
    s = client.get("/api/settings").json()
    for key, value in {**PERIOD_RULE, "fiscal_extra_week_period": "4"}.items():
        assert s[key] == value, key
    info = s["fiscal_calendar_info"]
    assert info["is_weeks"] and info["period_count"] == 13
    assert info["has_quarters"] is False
    assert len(info["this_year"]["periods"]) == 13
    assert info["sentence"].startswith("Fiscal year FY")
    # sending the same values again changes nothing and is fine
    r = client.put(
        "/api/settings", json={**PERIOD_RULE, "fiscal_extra_week_period": "4"}
    )
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "key, value",
    [
        ("fiscal_calendar", "months"),
        ("fiscal_calendar", "445"),
        ("fiscal_year_end_weekday", "sunday"),
        ("fiscal_year_end_month", "6"),
        ("fiscal_year_end_rule", "nearest"),
        ("fiscal_extra_week_period", "2"),
        ("fiscal_year_start_month", "7"),
    ],
)
def test_a_period_calendar_cannot_be_changed(client, key, value):
    assert client.put("/api/settings", json=PERIOD_RULE).status_code == 200
    before = client.get("/api/settings").json()
    r = client.put("/api/settings", json={key: value, "company_name": "Larkspur Diner"})
    assert r.status_code == 422, key
    detail = r.json()["detail"]
    assert "cannot be changed" in detail and "13 four-week periods" in detail
    assert "Nothing was saved." in detail
    after = client.get("/api/settings").json()
    assert after[key] == before[key]
    assert after["company_name"] == before["company_name"]


# ── the fiscal year on a day (part 3) ────────────────────────────────────

TODAY = D(2026, 12, 13)  # FY2026 under PERIOD_RULE: Dec 28, 2025 - Dec 26, 2026


def test_profit_loss_default_range_follows_the_period_year(client, monkeypatch):
    from app.routes.reports import financial

    monkeypatch.setattr(financial, "date", _frozen_date(TODAY))
    assert client.put("/api/settings", json=PERIOD_RULE).status_code == 200
    data = client.get("/api/reports/profit-loss").json()
    assert data["start_date"] == "2025-12-28"
    assert data["end_date"] == "2026-12-13"


def test_trial_balance_for_an_end_date_starts_on_that_dates_period_year(client):
    assert client.put("/api/settings", json=PERIOD_RULE).status_code == 200
    # FY2022 had 53 weeks: Dec 26, 2021 - Dec 31, 2022
    data = client.get("/api/reports/trial-balance?end_date=2022-12-31").json()
    assert data["start_date"] == "2021-12-26"


def test_journal_opens_on_the_period_year(client, monkeypatch):
    from app.routes import journal

    assert client.put("/api/settings", json=PERIOD_RULE).status_code == 200
    monkeypatch.setattr(journal, "date_type", _frozen_date(TODAY))
    text = json.dumps(client.get("/api/journal").json())
    assert "2025-12-28" in text and "2026-12-26" in text


def test_dashboard_and_nonprofit_follow_the_period_year(
    client, db_session, monkeypatch
):
    from app.services import dashboard_widgets, nonprofit

    monkeypatch.setattr(dashboard_widgets, "date", _frozen_date(TODAY))
    monkeypatch.setattr(nonprofit, "date", _frozen_date(TODAY))
    assert client.put("/api/settings", json=PERIOD_RULE).status_code == 200
    data = dashboard_widgets.pnl_ytd(db_session)
    assert data["year"] == "FY2026"
    # one point per fiscal period so far (#1504, part 5): Period 1 starts
    # Dec 28, 2025 and today is in Period 13
    assert data["months"][0]["month"] == "P1"
    assert data["months"][0]["start"] == "2025-12-28"
    assert data["months"][-1]["month"] == "P13"
    assert len(data["months"]) == 13
    assert nonprofit.default_period(db_session) == (D(2025, 12, 28), TODAY)


# ── one wording for each scheme ──────────────────────────────────────────


def test_each_scheme_has_one_name_in_python_and_in_the_browser():
    """fiscal_calendar.SCHEME_NAMES names each scheme for the server's
    refusal, the budgets note and Budget vs Actual; the browser's
    FiscalCalendar.SCHEME_NAMES (Settings' choices and its locked
    sentence) says the same words, and each tells the schemes apart."""
    import re

    root = Path(__file__).resolve().parent.parent / "app/static/js"
    js = (root / "fiscal_calendar.js").read_text(encoding="utf-8")
    block = re.search(r"SCHEME_NAMES: \{(.*?)\n    \},", js, re.S).group(1)
    browser = {k: v for k, v in re.findall(r"'?(\w+)'?: '([^']*)',", block)}
    assert browser == fc.SCHEME_NAMES
    assert fc.SCHEME_NAMES["445"] == (
        "4-4-5 (12 periods, quarters of 4, 4 and 5 weeks)"
    )
    assert len(set(fc.SCHEME_NAMES.values())) == len(fc.SCHEME_NAMES)
    # Settings names them from there, with no words of its own
    settings = (root / "settings.js").read_text(encoding="utf-8")
    assert "FiscalCalendar.SCHEME_NAMES" in settings
    assert "quarters of" not in settings.split("_fiscalSchemes() {")[1].split("},")[0]
    for words in fc.SCHEME_NAMES.values():
        if words != "Months":
            assert f"'{words}'" not in settings
    assert "quarters of 13 weeks)" not in settings
