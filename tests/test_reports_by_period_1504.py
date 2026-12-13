"""Reports by fiscal period (#1504, part 2).

On a period fiscal calendar the Profit & Loss offers a column per fiscal
Period (each clipped to the range like weeks, named by its period and its
dates), its Quarter columns are the fiscal quarters (refused on 13 four-week
periods, which have none), and a prior-year comparison of a range that
starts on a period's first day reads the same periods of the prior fiscal
year. A company on months sees none of it: Period is refused there and its
months, quarters and comparisons read exactly as before.

The books: a sale every Monday from December 27, 2021 to December 25, 2023,
each a different amount, across FY2022 (53 weeks: December 26, 2021 to
December 31, 2022 under "the last Saturday of December") and FY2023 (52
weeks: January 1 to December 30, 2023).
"""

import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app.services import fiscal_calendar as fc
from app.services import fiscal_ranges as fr
from app.services.accounting import create_journal_entry

D = date
RULE = {
    "fiscal_year_end_weekday": "saturday",
    "fiscal_year_end_month": "12",
    "fiscal_year_end_rule": "last",
    "fiscal_extra_week_period": "last",
}
P13_RULE = {**RULE, "fiscal_calendar": "periods_13"}
Q445_RULE = {**RULE, "fiscal_calendar": "445"}
P13 = fc.from_settings(P13_RULE)
Q445 = fc.from_settings(Q445_RULE)
FY2022 = "start_date=2021-12-26&end_date=2022-12-31"
KEYS = {
    "operating_income": "total_operating_income",
    "operating_expenses": "total_operating_expenses",
    "net_income": "net_income",
}


def _line(a, dr=0, cr=0):
    return {"account_id": a.id, "debit": Decimal(str(dr)), "credit": Decimal(str(cr))}


@pytest.fixture(name="weekly")
def weekly_fixture(db_session, seed_accounts):
    cash, sales, ads = (
        seed_accounts["1000"],
        seed_accounts["4000"],
        seed_accounts["6000"],
    )
    day, n = D(2021, 12, 27), 0
    while day <= D(2023, 12, 25):
        amount = 100 + n
        create_journal_entry(
            db_session,
            day,
            "weekly sale",
            [_line(cash, amount), _line(sales, cr=amount)],
        )
        if n % 3 == 0:
            create_journal_entry(
                db_session, day, "ads", [_line(ads, 10), _line(cash, cr=10)]
            )
        day += timedelta(days=7)
        n += 1
    db_session.commit()
    return seed_accounts


def _calendar(client, rule):
    r = client.put("/api/settings", json=rule)
    assert r.status_code == 200, r.text


def _get(client, path):
    r = client.get(path)
    assert r.status_code == 200, r.text
    return r.json()


def _pl(client, start, end):
    return _get(client, f"/api/reports/profit-loss?start_date={start}&end_date={end}")


def _ties(client, d):
    """Every column is the plain P&L for its own dates, and the columns add
    up to the Total, which is the P&L for the whole range."""
    for c in d["columns"]:
        plain = _pl(client, c["start_date"], c["end_date"])
        for col_key, pl_key in KEYS.items():
            assert c[col_key] == plain[pl_key], (c["name"], col_key)
    for col_key in KEYS:
        added = sum(Decimal(str(c[col_key])) for c in d["columns"])
        assert added == Decimal(str(d[f"total_{col_key}"])), col_key
    whole = _pl(client, d["start_date"], d["end_date"])
    for col_key, pl_key in KEYS.items():
        assert d[f"total_{col_key}"] == whole[pl_key], col_key
    for rows in d["accounts"].values():
        for a in rows:
            assert sum(Decimal(str(x)) for x in a["amounts"]) == Decimal(
                str(a["total"])
            )


# ── the pure ranges ──────────────────────────────────────────────────────


def test_period_spans_clip_the_first_and_last():
    spans = fr.period_spans(P13, D(2022, 2, 1), D(2022, 3, 31))
    assert [(p.number, lo, hi) for p, lo, hi in spans] == [
        (2, D(2022, 2, 1), D(2022, 2, 19)),
        (3, D(2022, 2, 20), D(2022, 3, 19)),
        (4, D(2022, 3, 20), D(2022, 3, 31)),
    ]


def test_quarter_spans_are_the_fiscal_quarters_and_none_on_13_periods():
    spans = fr.quarter_spans(Q445, D(2021, 12, 26), D(2022, 12, 31))
    assert [(n, lo, hi) for n, _s, _e, lo, hi in spans] == [
        (1, D(2021, 12, 26), D(2022, 3, 26)),
        (2, D(2022, 3, 27), D(2022, 6, 25)),
        (3, D(2022, 6, 26), D(2022, 9, 24)),
        # the 53rd week is in period 12, so the fourth quarter is 14 weeks
        (4, D(2022, 9, 25), D(2022, 12, 31)),
    ]
    assert fr.quarter_spans(P13, D(2022, 1, 1), D(2022, 12, 31)) is None


@pytest.mark.parametrize(
    "start, end, prior",
    [
        # a whole period: FY2023's period 13 (4 weeks) against FY2022's
        # (5 weeks, it holds the 53rd week), and back again
        (D(2023, 12, 3), D(2023, 12, 30), (D(2022, 11, 27), D(2022, 12, 31))),
        (D(2022, 11, 27), D(2022, 12, 31), (D(2021, 11, 28), D(2021, 12, 25))),
        # period to date: the same number of days into last year's period
        (D(2022, 11, 27), D(2022, 12, 10), (D(2021, 11, 28), D(2021, 12, 11))),
        # into the 53rd week: last year's period has no such days, so it
        # stops at that period's last day
        (D(2022, 11, 27), D(2022, 12, 29), (D(2021, 11, 28), D(2021, 12, 25))),
        # a whole year: 371 days against 364, and 364 against 371
        (D(2021, 12, 26), D(2022, 12, 31), (D(2020, 12, 27), D(2021, 12, 25))),
        (D(2023, 1, 1), D(2023, 12, 30), (D(2021, 12, 26), D(2022, 12, 31))),
        # year to date: the same count of days into last year
        (D(2023, 1, 1), D(2023, 5, 10), (D(2021, 12, 26), D(2022, 5, 4))),
    ],
)
def test_prior_year_range_on_13_periods(start, end, prior):
    assert fr.prior_year_range(P13, start, end) == prior


def test_prior_year_of_a_fiscal_quarter_is_last_years_quarter():
    q4_2023 = fc.quarters(Q445, D(2023, 12, 1))[3]
    q4_2022 = fc.quarters(Q445, D(2022, 12, 1))[3]
    assert fr.prior_year_range(Q445, q4_2023[1], q4_2023[2]) == (q4_2022[1], q4_2022[2])
    assert (q4_2022[2] - q4_2022[1]).days + 1 == 14 * 7


def test_the_53rd_week_in_a_named_period_moves_the_comparison_with_it():
    cal = fc.from_settings({**P13_RULE, "fiscal_extra_week_period": "4"})
    p4 = fc.periods(cal, D(2022, 6, 1))[3]
    assert p4.weeks == 5
    prior = fc.periods(cal, D(2021, 6, 1))[3]
    assert fr.prior_year_range(cal, p4.start, p4.end) == (prior.start, prior.end)
    # period 5 starts a week later in FY2022, and still compares with period 5
    p5 = fc.periods(cal, D(2022, 6, 1))[4]
    prior5 = fc.periods(cal, D(2021, 6, 1))[4]
    assert fr.prior_year_range(cal, p5.start, p5.end) == (prior5.start, prior5.end)


def test_custom_ranges_and_months_keep_the_same_dates_a_year_earlier():
    assert fr.prior_year_range(P13, D(2023, 2, 1), D(2023, 2, 28)) is None
    assert (
        fr.prior_year_range(fc.FiscalCalendar(), D(2023, 1, 1), D(2023, 1, 31)) is None
    )
    assert fr.prior_year_as_of(fc.FiscalCalendar(), D(2023, 12, 30)) is None
    assert fr.prior_year_as_of(P13, D(2023, 12, 30)) == D(2022, 12, 31)


def test_the_shared_periods_table_the_browser_is_pinned_to():
    path = Path(__file__).parent / "fixtures" / "fiscal_report_periods_1504.json"
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    assert any(len(c["periods"]) == 13 for c in cases)
    assert any(c["quarters"] is None for c in cases)
    assert any(
        any(p[4] == 5 for p in c["periods"]) for c in cases if len(c["periods"]) == 13
    )
    for c in cases:
        cal = fc.from_settings(c["settings"])
        on = D.fromisoformat(c["on"])
        got = [
            [p.number, p.start.isoformat(), p.end.isoformat(), p.quarter, p.weeks]
            for p in fc.periods(cal, on)
        ]
        assert got == c["periods"], c["on"]
        assert fc.period_of(cal, on).number == c["period_of"]
        qs = fc.quarters(cal, on)
        want = (
            None
            if qs is None
            else [[n, s.isoformat(), e.isoformat()] for n, s, e in qs]
        )
        assert want == c["quarters"]


# ── Period columns ───────────────────────────────────────────────────────


def test_13_periods_a_column_per_period_of_a_53_week_year(client, weekly):
    _calendar(client, P13_RULE)
    d = _get(client, f"/api/reports/profit-loss?{FY2022}&columns=period")
    assert d["columns_by"] == "period"
    names = [c["name"] for c in d["columns"]]
    assert len(names) == 13
    assert names[0] == "Period 1: Dec 26, 2021–Jan 22, 2022"
    assert names[12] == "Period 13: Nov 27–Dec 31, 2022"  # five weeks
    _ties(client, d)


def test_period_columns_are_clipped_to_the_range(client, weekly):
    _calendar(client, P13_RULE)
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2022-02-01&end_date=2022-03-31"
        "&columns=period",
    )
    assert [c["name"] for c in d["columns"]] == [
        "Period 2: Feb 1–19, 2022",
        "Period 3: Feb 20–Mar 19, 2022",
        "Period 4: Mar 20–31, 2022",
    ]
    assert (d["columns"][0]["start_date"], d["columns"][-1]["end_date"]) == (
        "2022-02-01",
        "2022-03-31",
    )
    _ties(client, d)


def test_445_periods_and_fiscal_quarters_of_a_53_week_year(client, weekly):
    _calendar(client, Q445_RULE)
    d = _get(client, f"/api/reports/profit-loss?{FY2022}&columns=period")
    assert len(d["columns"]) == 12
    # period 12 is five weeks, six with the 53rd
    assert d["columns"][11]["name"] == "Period 12: Nov 20–Dec 31, 2022"
    _ties(client, d)
    q = _get(client, f"/api/reports/profit-loss?{FY2022}&columns=quarter")
    assert [c["name"] for c in q["columns"]] == [
        "Q1: Dec 26, 2021–Mar 26, 2022",
        "Q2: Mar 27–Jun 25, 2022",
        "Q3: Jun 26–Sep 24, 2022",
        "Q4: Sep 25–Dec 31, 2022",
    ]
    _ties(client, q)
    # Month stays calendar months on a period calendar
    m = _get(
        client,
        "/api/reports/profit-loss?start_date=2022-01-01&end_date=2022-02-28"
        "&columns=month",
    )
    assert [c["name"] for c in m["columns"]] == ["Jan 2022", "Feb 2022"]


def test_period_columns_export(client, weekly):
    _calendar(client, P13_RULE)
    csv = client.get(f"/api/reports/profit-loss/csv?{FY2022}&columns=period")
    assert csv.status_code == 200, csv.text[:300]
    assert "by-period" in csv.headers["content-disposition"]
    assert "Period 13: Nov 27–Dec 31, 2022" in csv.text
    assert "by Period" in csv.text


def test_refusals_in_plain_sentences(client, weekly):
    r = client.get(f"/api/reports/profit-loss?{FY2022}&columns=period")
    assert r.status_code == 422
    assert r.json()["detail"].startswith("Period columns need a period fiscal calendar")
    _calendar(client, P13_RULE)
    r = client.get(f"/api/reports/profit-loss?{FY2022}&columns=quarter")
    assert r.status_code == 422
    assert "13 four-week periods, which has no quarters" in r.json()["detail"]
    for path in ("/api/reports/profit-loss/csv", "/api/reports/profit-loss/pdf"):
        assert client.get(f"{path}?{FY2022}&columns=quarter").status_code == 422


# ── prior-year comparisons through the reports ───────────────────────────


def test_pl_compares_period_13_with_last_years_period_13(client, weekly):
    _calendar(client, P13_RULE)
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2023-12-03&end_date=2023-12-30"
        "&compare=prior_year",
    )
    assert (d["prior"]["start_date"], d["prior"]["end_date"]) == (
        "2022-11-27",
        "2022-12-31",
    )
    plain = _pl(client, "2022-11-27", "2022-12-31")
    assert d["prior"]["net_income"] == plain["net_income"]
    # a custom range still compares with the same dates a year earlier
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2023-02-01&end_date=2023-02-28"
        "&compare=prior_year",
    )
    assert (d["prior"]["start_date"], d["prior"]["end_date"]) == (
        "2022-02-01",
        "2022-02-28",
    )


def test_balance_sheet_compares_with_last_years_year_end(client, weekly):
    _calendar(client, P13_RULE)
    d = _get(
        client, "/api/reports/balance-sheet?as_of_date=2023-12-30&compare=prior_year"
    )
    assert d["prior"]["as_of_date"] == "2022-12-31"


def test_statement_of_activities_compares_by_period(client, weekly):
    _calendar(client, P13_RULE)
    r = client.get(
        "/api/reports/statement-of-activities?start_date=2023-01-01"
        "&end_date=2023-12-30&compare=prior_year"
    )
    assert r.status_code == 200, r.text
    prior = r.json()["prior"]
    assert (prior["start_date"], prior["end_date"]) == ("2021-12-26", "2022-12-31")


# ── a company on months sees no change ───────────────────────────────────


def test_months_company_reads_as_before(client, weekly):
    assert client.get("/api/settings").json()["fiscal_calendar"] == "months"
    q = _get(
        client,
        "/api/reports/profit-loss?start_date=2022-01-01&end_date=2022-12-31"
        "&columns=quarter",
    )
    assert [c["name"] for c in q["columns"]] == [
        "Jan–Mar 2022",
        "Apr–Jun 2022",
        "Jul–Sep 2022",
        "Oct–Dec 2022",
    ]
    m = _get(
        client,
        "/api/reports/profit-loss?start_date=2022-01-10&end_date=2022-02-28"
        "&columns=month",
    )
    assert [c["name"] for c in m["columns"]] == ["Jan 10–31, 2022", "Feb 2022"]
    d = _get(
        client,
        "/api/reports/profit-loss?start_date=2023-01-01&end_date=2023-12-30"
        "&compare=prior_year",
    )
    assert (d["prior"]["start_date"], d["prior"]["end_date"]) == (
        "2022-01-01",
        "2022-12-30",
    )
    b = _get(
        client, "/api/reports/balance-sheet?as_of_date=2023-12-30&compare=prior_year"
    )
    assert b["prior"]["as_of_date"] == "2022-12-30"
    r = client.get(
        "/api/reports/statement-of-activities?start_date=2023-01-01"
        "&end_date=2023-12-30&compare=prior_year"
    )
    assert r.json()["prior"]["start_date"] == "2022-01-01"
    r = client.get("/api/reports/profit-loss?start_date=2022-01-01&columns=banana")
    assert r.status_code == 422
    assert r.json()["detail"] == "columns must be month, quarter, week or left out"


def test_period_columns_pdf(client, weekly, monkeypatch):
    # the page is made and handed to a stand-in writer, so this runs where
    # the PDF engine is not installed too
    from app.services import pdf_service

    pages = []
    monkeypatch.setattr(
        pdf_service,
        "_write_pdf",
        lambda html: pages.append(html) or b"%PDF-1.7 stand-in",
    )
    _calendar(client, P13_RULE)
    pdf = client.get(f"/api/reports/profit-loss/pdf?{FY2022}&columns=period")
    assert pdf.status_code == 200, pdf.text[:300]
    assert "by-period" in pdf.headers["content-disposition"]
    assert len(pages) == 1 and "Profit &amp; Loss by Period" in pages[0]


def test_fiscal_quarter_columns_say_so_and_months_say_quarter(
    client, weekly, monkeypatch
):
    # Columns: Fiscal quarter is titled "Profit & Loss by Fiscal Quarter" on
    # a period calendar (PDF and CSV); a months company's stays "Profit &
    # Loss by Quarter" exactly, and the file names stay -by-quarter
    from app.services import pdf_service

    pages = []
    monkeypatch.setattr(
        pdf_service,
        "_write_pdf",
        lambda html: pages.append(html) or b"%PDF-1.7 stand-in",
    )
    months = "start_date=2022-01-01&end_date=2022-12-31&columns=quarter"
    pdf = client.get(f"/api/reports/profit-loss/pdf?{months}")
    assert pdf.status_code == 200, pdf.text[:300]
    assert "by-quarter" in pdf.headers["content-disposition"]
    assert "Profit &amp; Loss by Quarter" in pages[-1]
    assert "Fiscal Quarter" not in pages[-1]
    csv = client.get(f"/api/reports/profit-loss/csv?{months}")
    assert csv.status_code == 200, csv.text[:300]
    assert "by-quarter" in csv.headers["content-disposition"]
    assert "Profit & Loss by Quarter" in csv.text
    assert "Fiscal Quarter" not in csv.text

    _calendar(client, Q445_RULE)
    pdf = client.get(f"/api/reports/profit-loss/pdf?{FY2022}&columns=quarter")
    assert pdf.status_code == 200, pdf.text[:300]
    assert "by-quarter" in pdf.headers["content-disposition"]
    assert "Profit &amp; Loss by Fiscal Quarter" in pages[-1]
    csv = client.get(f"/api/reports/profit-loss/csv?{FY2022}&columns=quarter")
    assert csv.status_code == 200, csv.text[:300]
    assert "Profit & Loss by Fiscal Quarter" in csv.text
    # Period columns keep their title
    csv = client.get(f"/api/reports/profit-loss/csv?{FY2022}&columns=period")
    assert "Profit & Loss by Period" in csv.text
