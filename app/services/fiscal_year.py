"""The company's fiscal year (#444, #1504).

``fiscal_year_start_month`` ("1"-"12") puts a months calendar's year on any
first-of-month; ``fiscal_calendar`` (#1504) can instead put the company on a
52/53-week year cut into periods (13 four-week periods, or 4-4-5 / 4-5-4 /
5-4-4). Either way these helpers answer "where does the fiscal year start",
so every report's default period, year to date, the dashboard's profit card
and nonprofit FY-to-date follow the company's year through them, never
through logic of their own. A January start on months (the default) is the
calendar year and changes nothing. Payroll forms (W-2, 941), sales tax and
1099s stay on the calendar year by law and never read this.

The date arithmetic lives in ``app.services.fiscal_calendar`` (pure); the
``db`` functions here read the settings once and hand them to it. The
browser mirrors the year bounds in app/static/js/fiscal_calendar.js.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.services import fiscal_calendar as fc
from app.services.settings_service import get_setting_raw

# The settings that make up the fiscal calendar, in the form's order.
CALENDAR_KEYS = (
    "fiscal_calendar",
    "fiscal_year_end_weekday",
    "fiscal_year_end_month",
    "fiscal_year_end_rule",
    "fiscal_extra_week_period",
)
# What each is called in a sentence.
CALENDAR_LABELS = {
    "fiscal_calendar": "The fiscal calendar",
    "fiscal_year_end_weekday": "The weekday the fiscal year ends on",
    "fiscal_year_end_month": "The month the fiscal year ends in",
    "fiscal_year_end_rule": "How the year end is chosen (last or nearest)",
    "fiscal_extra_week_period": "The period that takes the 53rd week",
    "fiscal_year_start_month": "The first month of the fiscal year",
}


def start_month(db: Session) -> int:
    """First month of the fiscal year, 1-12 (1 = calendar year, the default).
    Read on a months calendar only; a period calendar's year starts on a day
    (fiscal_calendar(db))."""
    raw = get_setting_raw(db, "fiscal_year_start_month")
    try:
        month = int(raw)
    except (TypeError, ValueError):
        return 1
    return month if 1 <= month <= 12 else 1


def fiscal_calendar(db: Session) -> fc.FiscalCalendar:
    """The company's fiscal calendar, read from its settings once. Hand it to
    the pure functions in app.services.fiscal_calendar."""
    from app.models.settings import DEFAULT_SETTINGS

    keys = (*CALENDAR_KEYS, "fiscal_year_start_month")
    stored = {}
    for key in keys:
        raw = get_setting_raw(db, key)
        stored[key] = DEFAULT_SETTINGS.get(key) if raw is None else raw
    return fc.from_settings(stored)


def _fy_start(month: int, on: date) -> date:
    """Most recent first-of-start-month on or before ``on`` (pure, months
    calendar)."""
    return fc.year_bounds(fc.FiscalCalendar(start_month=month), on)[0]


def _fy_bounds(month: int, on: date) -> tuple[date, date]:
    """Start and last day of the months-calendar fiscal year containing
    ``on`` (pure)."""
    return fc.year_bounds(fc.FiscalCalendar(start_month=month), on)


def fiscal_year_start(db: Session, on: date) -> date:
    """First day of the fiscal year containing ``on``."""
    return fc.year_bounds(fiscal_calendar(db), on)[0]


def fiscal_year_bounds(db: Session, on: date) -> tuple[date, date]:
    """First and last day of the fiscal year containing ``on``."""
    return fc.year_bounds(fiscal_calendar(db), on)


def fiscal_year_to_date(db: Session, today: date | None = None) -> tuple[date, date]:
    """The fiscal year's first day through ``today`` (today by default)."""
    today = today or date.today()
    return fiscal_year_start(db, today), today


def fiscal_year_label(start: date, end: date) -> str:
    """ "2026" for a calendar year, "FY2027" when it spans two (labelled by the
    year it ends in, as accountants name a fiscal year); a 52/53-week year by
    the year of its year-end month (fiscal_calendar.year_label)."""
    return fc.year_label(start, end)


# ── the no-switching rule (#1504) ────────────────────────────────────────


def calendar_refusals(db: Session, cleaned: dict) -> list[str]:
    """Why a settings save may not change the fiscal calendar, as sentences
    (empty when it may). ``cleaned`` is the save's validated values.

    A company on months may move to a period calendar once. Once it is on
    one, the scheme, the year-end rule, the 53rd-week choice and the start
    month (which a period calendar does not read) stay as they are, and it
    cannot go back to months. A value sent unchanged is fine. Also checks
    that a named 53rd-week period exists in the scheme being saved."""
    from app.models.settings import DEFAULT_SETTINGS

    def stored(key):
        raw = get_setting_raw(db, key)
        return DEFAULT_SETTINGS.get(key) if raw is None else raw

    problems = []
    now = stored("fiscal_calendar")
    if now in fc.PERIOD_WEEKS:
        name = fc.SCHEME_NAMES[now]
        for key in (*CALENDAR_KEYS, "fiscal_year_start_month"):
            if key in cleaned and cleaned[key] != stored(key):
                problems.append(
                    f"{CALENDAR_LABELS[key]} cannot be changed: this company's "
                    f"fiscal calendar is set to {name}, and a period calendar "
                    "stays as it was set."
                )
        return problems
    scheme = cleaned.get("fiscal_calendar", now)
    extra = cleaned.get("fiscal_extra_week_period", stored("fiscal_extra_week_period"))
    if scheme in fc.PERIOD_WEEKS and extra != fc.EXTRA_WEEK_LAST:
        count = len(fc.PERIOD_WEEKS[scheme])
        if int(extra) > count:
            problems.append(
                f"The period that takes the 53rd week must be one of the "
                f"year's {count} periods, 1 to {count}, or the last period."
            )
    return problems
