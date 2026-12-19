"""Report ranges on a period fiscal calendar (#1504, part 2).

Pure functions over ``app.services.fiscal_calendar``: the fiscal periods and
quarters a report range spans (its Period and Quarter columns), and the
prior-year range a comparison reads. Nothing here counts periods itself; it
asks the calendar.

On a ``months`` calendar none of this is used: the reports keep their
calendar-month columns and their "the same dates one year earlier"
comparison exactly as before.

The prior-year rule on a period calendar (``prior_year_range``): a range
that starts on the first day of a fiscal period (a whole period, quarter or
year, several whole periods, or any of them to date) compares with the same
periods of the prior fiscal year. The start maps to the first day of the
prior year's period with the same number; the end maps to the same day of
its period in the prior year (the same count of days in), so period 7 to
date compares with the same number of days of last year's period 7. A range
that ends on its period's last day compares through the prior period's last
day, whatever their lengths. When one of the two years has 53 weeks the
period holding the 53rd week is a week longer than its partner: a whole
period, quarter or year compares whole with whole (35 days against 28, or
371 against 364), and a to-date range that runs into the extra week stops at
the end of the shorter prior period, which has no matching days. A range
that does not start on a period's first day is a custom range and compares
with the same dates one year earlier, as before.
"""

from __future__ import annotations

from datetime import date, timedelta

from app.services import fiscal_calendar as fc


def period_spans(
    cal: fc.FiscalCalendar, start: date, end: date
) -> list[tuple[fc.Period, date, date]]:
    """Every fiscal period overlapping ``start``..``end``, in order, with
    its dates clipped to the range: [(period, lo, hi)]."""
    out = []
    on = start
    while on <= end:
        p = fc.period_of(cal, on)
        out.append((p, max(p.start, start), min(p.end, end)))
        on = p.end + timedelta(days=1)
    return out


def quarter_spans(
    cal: fc.FiscalCalendar, start: date, end: date
) -> list[tuple[int, date, date, date, date]] | None:
    """Every fiscal quarter overlapping ``start``..``end``, in order:
    [(number, quarter start, quarter end, lo, hi)] with lo/hi clipped to
    the range. None on a scheme without quarters (13 four-week periods)."""
    if not cal.has_quarters:
        return None
    out = []
    on = start
    while on <= end:
        for n, qs, qe in fc.quarters(cal, on):
            if qs <= on <= qe:
                out.append((n, qs, qe, max(qs, start), min(qe, end)))
                on = qe + timedelta(days=1)
                break
        else:  # pragma: no cover - a year's quarters cover it
            raise AssertionError("unreachable")
    return out


def _same_day_prior_year(cal: fc.FiscalCalendar, on: date) -> date:
    """``on``'s place in the same period of the prior fiscal year: a
    period's last day maps to the prior period's last day, any other day
    to the same count of days into the prior period, stopping at its last
    day when the prior period is the shorter."""
    p = fc.period_of(cal, on)
    q = fc.same_period_prior_year(cal, on)
    if on == p.end:
        return q.end
    return min(q.start + (on - p.start), q.end)


def prior_year_range(
    cal: fc.FiscalCalendar, start: date, end: date
) -> tuple[date, date] | None:
    """The prior-year range a comparison reads on a period calendar (see
    the module's words), or None when the calendar is months or the range
    is a custom one (it does not start on a period's first day): the
    caller then compares with the same dates one year earlier."""
    if not cal.is_weeks or end < start:
        return None
    if fc.period_of(cal, start).start != start:
        return None
    return fc.same_period_prior_year(cal, start).start, _same_day_prior_year(cal, end)


def prior_year_as_of(cal: fc.FiscalCalendar, as_of: date) -> date | None:
    """The date a Balance Sheet compares with on a period calendar: the
    same day of the same period of the prior fiscal year (a period's or
    the year's last day maps to the prior one's last day). None on months,
    where it stays the same date one year earlier."""
    if not cal.is_weeks:
        return None
    return _same_day_prior_year(cal, as_of)
