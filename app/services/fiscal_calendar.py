"""The company's fiscal calendar (#1504): months, or a 52/53-week year cut
into periods.

Every function here is pure: it takes a ``FiscalCalendar`` (the settings,
read once by ``app.services.fiscal_year.fiscal_calendar(db)``) and a date,
and touches no database. Callers never count periods themselves:
``periods(cal, on)`` says how many a year has (12 or 13) and
``quarters(cal, on)`` says whether it has quarters at all (``None`` for 13
four-week periods).

Schemes (the ``fiscal_calendar`` setting):

* ``months`` (the default): the fiscal year starts on the 1st of
  ``fiscal_year_start_month``; its periods are the twelve months and its
  quarters three months each. This is the calendar every company had before
  #1504, and every answer is the same as before.
* ``periods_13``: thirteen four-week periods, no quarters.
* ``445``, ``454``, ``544``: twelve periods in four quarters of 13 weeks;
  each quarter's periods are 4, 4 and 5 weeks long in the order the name
  says.

A period year ends on the chosen weekday, either the last one in the
year-end month (``last``) or the one nearest that month's last day
(``nearest``, which may fall up to three days into the next month); the next
year starts the following day. A year is 52 weeks (364 days), or 53 (371)
when the rule says so, and the 53rd week goes into one period: the last, or
the one the company named. A year is named by the calendar year of its
year-end month ("FY2026"), whatever day it ends on.

Nothing here changes a stored date or entry: the calendar only decides how
dates are grouped.
"""

from __future__ import annotations

import calendar as _calendar
from dataclasses import dataclass
from datetime import date, timedelta

MONTHS = "months"
# scheme -> the length of each period in weeks, in a 52-week year
PERIOD_WEEKS: dict[str, tuple[int, ...]] = {
    "periods_13": (4,) * 13,
    "445": (4, 4, 5) * 4,
    "454": (4, 5, 4) * 4,
    "544": (5, 4, 4) * 4,
}
SCHEMES = (MONTHS, *PERIOD_WEEKS)
SCHEME_NAMES = {
    MONTHS: "Months",
    "periods_13": "13 four-week periods",
    "445": "4-4-5 (12 periods, quarters of 4, 4 and 5 weeks)",
    "454": "4-5-4 (12 periods, quarters of 4, 5 and 4 weeks)",
    "544": "5-4-4 (12 periods, quarters of 5, 4 and 4 weeks)",
}
# stored weekday names, in Python's date.weekday() order (Monday = 0)
WEEKDAYS = (
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
)
END_RULES = ("last", "nearest")
EXTRA_WEEK_LAST = "last"


@dataclass(frozen=True)
class FiscalCalendar:
    """The rule a company's fiscal year follows.

    ``scheme`` is one of SCHEMES. ``start_month`` (1-12) is read only on
    ``months``; the rest only on a period scheme: ``end_weekday`` (0 =
    Monday ... 6 = Sunday), ``end_month`` (1-12), ``end_rule`` ("last" or
    "nearest") and ``extra_week_period`` (1-based, or None for the last
    period)."""

    scheme: str = MONTHS
    start_month: int = 1
    end_weekday: int = 5
    end_month: int = 12
    end_rule: str = "last"
    extra_week_period: int | None = None

    @property
    def is_weeks(self) -> bool:
        """True on a 52/53-week scheme, False on months."""
        return self.scheme in PERIOD_WEEKS

    @property
    def period_count(self) -> int:
        """Periods in a year: 12 on months and the quarter schemes, 13 on
        periods_13."""
        return len(PERIOD_WEEKS[self.scheme]) if self.is_weeks else 12

    @property
    def has_quarters(self) -> bool:
        """False only for 13 four-week periods."""
        return self.period_count == 12


@dataclass(frozen=True)
class Period:
    """One period of a fiscal year. ``quarter`` is None on a scheme without
    quarters; ``weeks`` is None on months. ``year_start``/``year_end`` are
    the bounds of the fiscal year the period belongs to."""

    number: int
    start: date
    end: date
    quarter: int | None
    weeks: int | None
    year_start: date
    year_end: date

    @property
    def name(self) -> str:
        """ "Period 3" on a period scheme, "Mar 2026" on months."""
        if self.weeks is None:
            return f"{self.start:%b} {self.start.year}"
        return f"Period {self.number}"

    @property
    def label(self) -> str:
        """The name with its year: "Period 3, FY2026" or "Mar 2026"."""
        if self.weeks is None:
            return self.name
        return f"{self.name}, {year_label(self.year_start, self.year_end)}"

    def as_dict(self) -> dict:
        return {
            "number": self.number,
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "quarter": self.quarter,
            "weeks": self.weeks,
            "name": self.name,
            "label": self.label,
        }


def from_settings(settings: dict) -> FiscalCalendar:
    """A FiscalCalendar from the stored settings (strings), forgiving of a
    missing or bad value: anything unreadable falls back to the default, and
    an unknown scheme to months."""

    def whole(key, low, high, default):
        try:
            n = int(str(settings.get(key) or "").strip())
        except ValueError:
            return default
        return n if low <= n <= high else default

    scheme = str(settings.get("fiscal_calendar") or MONTHS).strip()
    if scheme not in SCHEMES:
        scheme = MONTHS
    weekday = str(settings.get("fiscal_year_end_weekday") or "").strip().lower()
    rule = str(settings.get("fiscal_year_end_rule") or "").strip().lower()
    extra = str(settings.get("fiscal_extra_week_period") or "").strip().lower()
    count = len(PERIOD_WEEKS[scheme]) if scheme in PERIOD_WEEKS else 12
    extra_n = int(extra) if extra.isdigit() and 1 <= int(extra) <= count else None
    return FiscalCalendar(
        scheme=scheme,
        start_month=whole("fiscal_year_start_month", 1, 12, 1),
        end_weekday=WEEKDAYS.index(weekday) if weekday in WEEKDAYS else 5,
        end_month=whole("fiscal_year_end_month", 1, 12, 12),
        end_rule=rule if rule in END_RULES else "last",
        extra_week_period=extra_n,
    )


# ── the year ─────────────────────────────────────────────────────────────


def year_end_in(cal: FiscalCalendar, year: int) -> date:
    """The last day of the period year named ``year`` (period schemes only):
    the chosen weekday that is the last in ``cal.end_month`` of ``year``, or
    the one nearest that month's last day."""
    last = date(year, cal.end_month, _calendar.monthrange(year, cal.end_month)[1])
    if cal.end_rule == "nearest":
        ahead = (cal.end_weekday - last.weekday()) % 7
        return last + timedelta(days=ahead - 7 if ahead > 3 else ahead)
    return last - timedelta(days=(last.weekday() - cal.end_weekday) % 7)


def year_bounds(cal: FiscalCalendar, on: date) -> tuple[date, date]:
    """First and last day of the fiscal year containing ``on``."""
    if not cal.is_weeks:
        y = on.year if on.month >= cal.start_month else on.year - 1
        start = date(y, cal.start_month, 1)
        return start, date(y + 1, cal.start_month, 1) - timedelta(days=1)
    for y in (on.year - 1, on.year, on.year + 1):
        end = year_end_in(cal, y)
        start = year_end_in(cal, y - 1) + timedelta(days=1)
        if start <= on <= end:
            return start, end
    raise AssertionError("unreachable: a date falls in one of three years")


def year_weeks(cal: FiscalCalendar, on: date) -> int | None:
    """52 or 53 for the period year containing ``on``; None on months."""
    if not cal.is_weeks:
        return None
    start, end = year_bounds(cal, on)
    return ((end - start).days + 1) // 7


def year_label(start: date, end: date) -> str:
    """A fiscal year's name, by the year it ends in: "2026" for a calendar
    year, "FY2027" for a month year that spans two. A 52/53-week year
    (364 or 371 days) is "FY<year>" by the calendar year of its year-end
    month: it ends at most three days past that month, so a year ending
    Saturday, January 2, 2027 under a "nearest the end of December" rule is
    FY2026."""
    days = (end - start).days + 1
    if days in (364, 371):
        return f"FY{(end - timedelta(days=3)).year}"
    return str(end.year) if start.year == end.year else f"FY{end.year}"


def year_to_date(cal: FiscalCalendar, on: date) -> tuple[date, date]:
    """Fiscal year to date: the year's first day through ``on``."""
    return year_bounds(cal, on)[0], on


def prior_year_bounds(cal: FiscalCalendar, on: date) -> tuple[date, date]:
    """The fiscal year before the one containing ``on``."""
    return year_bounds(cal, year_bounds(cal, on)[0] - timedelta(days=1))


# ── periods and quarters ─────────────────────────────────────────────────


def periods(cal: FiscalCalendar, on: date) -> list[Period]:
    """The periods of the fiscal year containing ``on``, in order: 12
    months, 13 four-week periods, or 12 periods of 4 and 5 weeks. In a
    53-week year the period that takes the extra week (the last unless the
    company named one) is a week longer."""
    y_start, y_end = year_bounds(cal, on)
    out: list[Period] = []
    if not cal.is_weeks:
        s = y_start
        for n in range(1, 13):
            e = date(s.year, s.month, _calendar.monthrange(s.year, s.month)[1])
            out.append(Period(n, s, e, (n - 1) // 3 + 1, None, y_start, y_end))
            s = e + timedelta(days=1)
        return out
    weeks = list(PERIOD_WEEKS[cal.scheme])
    if ((y_end - y_start).days + 1) // 7 == 53:
        weeks[(cal.extra_week_period or len(weeks)) - 1] += 1
    quarters = cal.has_quarters
    s = y_start
    for i, w in enumerate(weeks):
        e = s + timedelta(days=7 * w - 1)
        out.append(
            Period(i + 1, s, e, i // 3 + 1 if quarters else None, w, y_start, y_end)
        )
        s = e + timedelta(days=1)
    return out


def period_of(cal: FiscalCalendar, on: date) -> Period:
    """The period containing ``on``."""
    for p in periods(cal, on):
        if p.start <= on <= p.end:
            return p
    raise AssertionError("unreachable: a year's periods cover it")


def period_to_date(cal: FiscalCalendar, on: date) -> tuple[date, date]:
    """Period to date: the first day of ``on``'s period through ``on``."""
    return period_of(cal, on).start, on


def previous_period(cal: FiscalCalendar, on: date) -> Period:
    """The period before the one containing ``on`` (across a year end, the
    prior year's last period)."""
    return period_of(cal, period_of(cal, on).start - timedelta(days=1))


def same_period_prior_year(cal: FiscalCalendar, on: date) -> Period:
    """The prior fiscal year's period with the same number as ``on``'s
    (period 7 against last year's period 7). Its length can differ when one
    of the two years has 53 weeks."""
    number = period_of(cal, on).number
    prior_start = prior_year_bounds(cal, on)[0]
    return periods(cal, prior_start)[number - 1]


def quarters(cal: FiscalCalendar, on: date) -> list[tuple[int, date, date]] | None:
    """The fiscal year's quarters as (number, start, end), or None when the
    scheme has none (13 four-week periods). In a 53-week year the quarter
    holding the longer period is a week longer."""
    if not cal.has_quarters:
        return None
    ps = periods(cal, on)
    return [(q + 1, ps[3 * q].start, ps[3 * q + 2].end) for q in range(4)]


# ── words ────────────────────────────────────────────────────────────────


def _long(d: date) -> str:
    return f"{d:%A}, {d:%B} {d.day}, {d.year}"


def describe_year(cal: FiscalCalendar, on: date) -> str:
    """One sentence a person can check their rule against, e.g. "Fiscal
    year FY2026 runs from Sunday, December 28, 2025 through Saturday,
    December 26, 2026: 52 weeks in 13 four-week periods." """
    start, end = year_bounds(cal, on)
    head = f"Fiscal year {year_label(start, end)} runs from {_long(start)} through {_long(end)}"
    if not cal.is_weeks:
        return head + "."
    weeks = year_weeks(cal, on)
    if cal.scheme == "periods_13":
        cut = "13 four-week periods"
    else:
        cut = f"12 periods ({'-'.join(cal.scheme)}) in four quarters"
    sentence = f"{head}: {weeks} weeks in {cut}."
    if weeks == 53:
        extra = cal.extra_week_period or cal.period_count
        sentence += f" Period {extra} has the 53rd week."
    return sentence


def summary(cal: FiscalCalendar, on: date) -> dict:
    """What the browser needs about the fiscal year containing ``on`` and
    the one before it (GET /api/settings carries it as
    ``fiscal_calendar_info``)."""

    def year(d: date) -> dict:
        s, e = year_bounds(cal, d)
        return {
            "start": s.isoformat(),
            "end": e.isoformat(),
            "label": year_label(s, e),
            "weeks": year_weeks(cal, d),
            "periods": [p.as_dict() for p in periods(cal, d)],
        }

    return {
        "scheme": cal.scheme,
        "is_weeks": cal.is_weeks,
        "period_count": cal.period_count,
        "has_quarters": cal.has_quarters,
        "this_year": year(on),
        "last_year": year(prior_year_bounds(cal, on)[0]),
        "this_period": period_of(cal, on).number,
        "sentence": describe_year(cal, on),
    }
