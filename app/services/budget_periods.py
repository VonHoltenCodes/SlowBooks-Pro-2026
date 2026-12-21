"""Budgets by fiscal period (#1504, part 4).

On the Months fiscal calendar a budget is twelve calendar months of a
calendar year, as it always was; a fiscal year that starts after January
reads those stored months in place (``fiscal_months``, #1517, at the end). On a period
fiscal calendar (13 four-week periods, 4-4-5, 4-5-4, 5-4-4) a budget holds
one amount per fiscal period of a fiscal year, and the year is named as the
calendar names it: FY2026 is ``year`` 2026 (fiscal_calendar.year_label, the
calendar year of the year-end month). The periods come from the calendar
(``fiscal_calendar.periods``); nothing here counts them.

Monthly budgets made before the company chose a period calendar (the
rule): they are kept exactly as entered, for their own calendar year, and
read as monthly budgets (the Budgets page shows them, read only, with their
own Budget vs Actual by calendar month). They are never spread into periods,
by days or otherwise: a 4- or 5-week period does not line up with a month,
so any split is a guess about when the money is spent, and that guess is the
person's to make. A fiscal year on a period calendar takes a new budget by
period. A company cannot switch calendars once it is on periods (#1504), so
a budget by period is never converted either.

Pure functions over a FiscalCalendar; no database here.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.services import fiscal_calendar as fc


def year_bounds(cal: fc.FiscalCalendar, year: int) -> tuple[date, date]:
    """First and last day of the period fiscal year named ``year`` (FY2026
    is 2026). Period calendars only."""
    return fc.year_end_in(cal, year - 1) + timedelta(days=1), fc.year_end_in(cal, year)


def year_of(cal: fc.FiscalCalendar, on: date) -> int:
    """The name (as a number) of the period fiscal year containing ``on``:
    2026 for FY2026."""
    start, end = fc.year_bounds(cal, on)
    return int(fc.year_label(start, end).removeprefix("FY"))


def year_periods(cal: fc.FiscalCalendar, year: int) -> list[fc.Period]:
    """The periods of the period fiscal year named ``year``."""
    return fc.periods(cal, year_bounds(cal, year)[1])


def span_words(lo: date, hi: date) -> str:
    """A period's own dates, short: "Dec 28, 2025–Jan 24, 2026",
    "Jan 25–Feb 21, 2026"."""
    if lo.year != hi.year:
        return f"{lo:%b} {lo.day}, {lo.year}–{hi:%b} {hi.day}, {hi.year}"
    if lo.month == hi.month:
        return f"{lo:%b} {lo.day}–{hi.day}, {hi.year}"
    return f"{lo:%b} {lo.day}–{hi:%b} {hi.day}, {hi.year}"


def period_entry(p: fc.Period) -> dict:
    """A period as the Budgets page and Budget vs Actual head it."""
    return {
        "number": p.number,
        "name": p.name,
        "start_date": p.start.isoformat(),
        "end_date": p.end.isoformat(),
        "weeks": p.weeks,
        "quarter": p.quarter,
        "dates": span_words(p.start, p.end),
    }


def slot_problem(
    cal: fc.FiscalCalendar, year: int, month: int | None, period: int | None
) -> str | None:
    """Why a budget amount cannot be saved for this slot, as a sentence, or
    None. On months a budget takes a month (as before; the month itself is
    not checked here, as it never was); on a period calendar a period of
    the year, and no month: monthly budgets from before the calendar
    changed are kept as entered, not changed."""
    if month is not None and period is not None:
        return "A budget amount is for a month or for a fiscal period, not both."
    if not cal.is_weeks:
        if period is not None:
            return (
                "Budgets by fiscal period need a period fiscal calendar, and "
                "this company's fiscal year is in months. Give a month, 1 to 12."
            )
        if month is None:
            return "Give the month the budget amount is for, 1 to 12."
        return None
    count = len(year_periods(cal, year))
    if month is not None:
        return (
            f"This company's fiscal calendar is {fc.SCHEME_NAMES[cal.scheme]}, "
            f"so a budget is entered by fiscal period: give a period, 1 to "
            f"{count}. Monthly budgets entered before the calendar changed "
            "are kept as entered and can be read, not changed."
        )
    if period is None or not 1 <= period <= count:
        return f"FY{year} has {count} periods: give a period, 1 to {count}."
    return None


def calendar_answer(
    cal: fc.FiscalCalendar, year: int, monthly_years: list[int]
) -> dict:
    """What the Budgets page needs to draw the year: whether budgets go by
    month or by period, and on a period calendar the year's periods and
    which years hold monthly budgets from before the calendar changed."""
    if not cal.is_weeks:
        return {
            "basis": "month",
            "year": year,
            "label": str(year),
            "periods": None,
            "has_quarters": True,
            "monthly_years": monthly_years,
        }
    start, end = year_bounds(cal, year)
    return {
        "basis": "period",
        "year": year,
        "label": fc.year_label(start, end),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "weeks": fc.year_weeks(cal, end),
        "scheme": cal.scheme,
        "scheme_name": fc.SCHEME_NAMES[cal.scheme],
        "sentence": fc.describe_year(cal, end),
        "periods": [period_entry(p) for p in fc.periods(cal, end)],
        "has_quarters": cal.has_quarters,
        "this_year": year_of(cal, date.today()),
        "monthly_years": monthly_years,
        "monthly_in_year": year in monthly_years,
    }


# ── a fiscal year of months that starts after January (#1517) ───────────
#
# Budgets are stored by calendar year and month, and stay that way: a
# company whose fiscal year runs July to June reads FY2027's budget in
# place, July to December 2026 and January to June 2027, and saves each
# month back under the calendar year it really is. Nothing stored moves,
# so a budget entered by calendar year before shows up in the fiscal years
# its months belong to. A January start is the calendar year: FY "2026" is
# the twelve months of 2026, as it always was.

MONTH_NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def fiscal_months(cal: fc.FiscalCalendar, fiscal_year: int) -> list[tuple[int, int]]:
    """The twelve stored (calendar year, month) slots of the months fiscal
    year named ``fiscal_year``, in fiscal order: FY2027 starting in July is
    (2026, 7) ... (2026, 12), (2027, 1) ... (2027, 6). Months calendars
    only."""
    y = fiscal_year - 1 if cal.start_month > 1 else fiscal_year
    m = cal.start_month
    out = []
    for _ in range(12):
        out.append((y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def months_year_bounds(cal: fc.FiscalCalendar, fiscal_year: int) -> tuple[date, date]:
    """First and last day of the months fiscal year named ``fiscal_year``."""
    first = fiscal_months(cal, fiscal_year)[0]
    return fc.year_bounds(cal, date(first[0], first[1], 1))


def month_entry(year: int, month: int) -> dict:
    """A stored month as the Budgets page and Budget vs Actual head it:
    "Jul" over "2026", "Jul 2026" in full."""
    name = MONTH_NAMES[month - 1]
    return {
        "key": f"{year}-{month:02d}",
        "year": year,
        "month": month,
        "name": name,
        "label": f"{name} {year}",
    }


def fiscal_months_answer(
    cal: fc.FiscalCalendar, fiscal_year: int, monthly_years: list[int]
) -> dict:
    """What the Budgets page needs to draw a months fiscal year by its name
    (GET /api/budgets/calendar?fiscal_year=): its label, dates, sentence
    and its twelve months in fiscal order, each with the calendar year it
    is stored under."""
    start, end = months_year_bounds(cal, fiscal_year)
    return {
        "basis": "month",
        "fiscal_year": fiscal_year,
        "label": fc.year_label(start, end),
        "start_month": cal.start_month,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "sentence": fc.describe_year(cal, end),
        "months": [month_entry(y, m) for y, m in fiscal_months(cal, fiscal_year)],
        "periods": None,
        "has_quarters": True,
        "this_year": year_of(cal, date.today()),
        "monthly_years": monthly_years,
    }
