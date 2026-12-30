"""Columns by day, week, month or year for the sales reports (#1907).

Income by Customer and Sales by Item take `columns`, the parameter the
Profit & Loss takes (#478): one column per day, week, month or fiscal year
of the period, and a Total column. Weeks and months are the P&L's own
(financial._period_columns: Sunday-to-Saturday weeks, calendar months, the
first and last clipped to the dates asked); a day is its date and a year
the company's fiscal year. The limit is the P&L's, MAX_PERIOD_COLUMNS, and
is refused in its sentence.

The figure in the columns is the one that ties to the P&L: Sales on Income
by Customer, Amount on Sales by Item. The report is run from its first day
through the end of each column, and a column is that run less the one
before it (the running figure less what the earlier columns took, as
cash_basis.running_share shares a settlement). The last run is the report
for the whole period, so the Total column is the report's own figure to
the cent, a row's columns add up to its Total, and a column's rows add up
to the report's total for that column's dates, on either basis: on the
cash basis a part-paid invoice is spread over its lines to the cent, and
figures rounded one column at a time would not add up to the row.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Callable, Optional

from fastapi import HTTPException, Query

from app.services.accounting import _q

# what each columns= choice is called on the page, the PDF and the CSV
SALES_COLUMNS_BY = {
    "day": "Day",
    "week": "Week",
    "month": "Month",
    "year": "Year",
}
# the next wider choice, for the sentence that refuses too many columns
_WIDER = {"day": " or weeks", "week": " or months", "month": " or years", "year": ""}

COLUMNS_QUERY = Query(
    default=None,
    description="day, week, month or year: one column per day, "
    "Sunday-to-Saturday week, month or fiscal year of the period, and a "
    "Total column (#1907)",
)


def checked(columns) -> Optional[str]:
    """The choice asked for, None for none; anything else is refused."""
    columns = columns if isinstance(columns, str) and columns else None
    if columns not in (None, *SALES_COLUMNS_BY):
        raise HTTPException(
            status_code=422,
            detail="columns must be day, week, month, year or left out",
        )
    return columns


def _column(name: str, lo: date, hi: date) -> dict:
    return {
        "key": f"{lo.isoformat()}_{hi.isoformat()}",
        "name": name,
        "start_date": lo.isoformat(),
        "end_date": hi.isoformat(),
    }


def period_columns(db, start: date, end: date, columns: str) -> list[dict]:
    """The period cut into days, weeks, months or fiscal years, the first
    and last clipped to the dates asked: [{key, name, start_date,
    end_date}], the P&L's columns. A day reads "Mar 5, 2026"; a whole
    fiscal year by its name ("2026", "FY2027"), a clipped one by its own
    dates."""
    from app.routes.reports.financial import (
        MAX_PERIOD_COLUMNS,
        _period_columns,
        _span_name,
    )

    too_many = HTTPException(
        status_code=400,
        detail=f"At most {MAX_PERIOD_COLUMNS} columns: choose a shorter period"
        + _WIDER[columns],
    )
    if columns == "day":
        if (end - start).days + 1 > MAX_PERIOD_COLUMNS:
            raise too_many
        return [
            _column(_span_name(on, on), on, on)
            for on in (start + timedelta(days=n) for n in range((end - start).days + 1))
        ]
    if columns == "year":
        from app.services import fiscal_calendar as fc
        from app.services.fiscal_year import fiscal_calendar

        cal = fiscal_calendar(db)
        out = []
        on = start
        while on <= end:
            year_start, year_end = fc.year_bounds(cal, on)
            lo, hi = max(year_start, start), min(year_end, end)
            whole = (lo, hi) == (year_start, year_end)
            name = fc.year_label(year_start, year_end) if whole else _span_name(lo, hi)
            out.append(_column(name, lo, hi))
            if len(out) > MAX_PERIOD_COLUMNS:
                raise too_many
            on = year_end + timedelta(days=1)
        return out
    try:
        return _period_columns(db, start, end, columns)
    except HTTPException as exc:
        if exc.status_code != 400:
            raise
        # the P&L's sentence offers quarters, which these reports have not
        raise too_many from None


def _money(value) -> Decimal:
    return _q(Decimal(str(value or 0)))


def spread(
    db,
    start: date,
    end: date,
    columns: str,
    report: Callable[[date], dict],
    figures: Callable[[dict], dict],
    total_key: str,
):
    """The report with a column per day, week, month or year.

    `report(through)` is the report from `start` through a date;
    `figures(data)` its rows as {key: (amount, row)}; `total_key` the key
    of its total. Returns (data, columns, cells, rows): the report for the
    whole period, the columns each with its `total`, {key: [amount per
    column]} and {key: row} for every row some column has a figure for.
    A row the whole period's report leaves out (its columns net to
    nothing) is still in `cells`, so every column adds up."""
    cols = period_columns(db, start, end, columns)
    cells: dict = {}
    rows: dict = {}
    prior: dict = {}
    prior_total = Decimal("0")
    data = None
    for n, col in enumerate(cols):
        data = report(date.fromisoformat(col["end_date"]))
        now = {}
        for key, (amount, row) in figures(data).items():
            now[key] = _money(amount)
            rows[key] = row
        for key in set(now) | set(prior):
            moved = now.get(key, Decimal("0")) - prior.get(key, Decimal("0"))
            if moved:
                cells.setdefault(key, [Decimal("0")] * len(cols))[n] = moved
        total = _money(data[total_key])
        col["total"] = float(total - prior_total)
        prior, prior_total = now, total
    if data is None:
        # no dates to cut (From after To): the report as it is, no columns
        data = report(end)
    return data, cols, cells, rows


def amounts(cells: dict, key, n: int) -> list[float]:
    """A row's figures across the `n` columns, zeros where it has none."""
    return [float(x) for x in cells.get(key) or [Decimal("0")] * n]
