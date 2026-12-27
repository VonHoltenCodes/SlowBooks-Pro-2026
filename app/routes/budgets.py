# ============================================================================
# Budget vs Actual — budgets per account with variance reporting
# Phase 10: Quick Wins + Medium Effort Features
# ============================================================================
#
# On the Months fiscal calendar a budget is twelve calendar months of a
# calendar year, as it always was. On a period fiscal calendar (#1504) it is
# one amount per fiscal period of a fiscal year (FY2026 is year 2026), and
# Budget vs Actual compares each period's budget with that period's actuals.
# Monthly budgets entered before the company moved to a period calendar are
# kept as entered and read as monthly budgets (basis=month), never spread
# into periods: app/services/budget_periods.py says the rule and why.
#
# A Months company whose fiscal year starts after January (#1517) reads its
# budget by fiscal year with `fiscal_year`: the twelve stored calendar
# months of that year, in fiscal order (FY2027 from July is July-December
# 2026 and January-June 2027), compared with the actuals of the same
# months. Nothing stored moves; `year` keeps reading a calendar year.


from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import and_, or_
from sqlalchemy import func as sqlfunc

from app.database import get_db
from app.models.budgets import Budget
from app.models.accounts import Account
from app.models.transactions import Transaction, TransactionLine
from app.schemas.budgets import BudgetCreate, BudgetResponse
from app.services import budget_periods
from app.services.fiscal_year import fiscal_calendar

router = APIRouter(prefix="/api/budgets", tags=["budgets"])

BASES = ("month", "period")


def _check_basis(basis: str | None) -> None:
    if basis is not None and basis not in BASES:
        raise HTTPException(
            status_code=422, detail="basis is month or period (or left out)."
        )


FISCAL_YEAR_HELP = (
    "The fiscal year by its name, as the reports name it (#1517): FY2027 "
    "is 2027. On Months with a fiscal year starting after January, its "
    "twelve calendar months in fiscal order (July 2026 to June 2027 for a "
    "July start), each read where it is stored, by calendar year and "
    "month; with a January start, the calendar year. On a period fiscal "
    "calendar, the budget by period of that fiscal year. Give `year` or "
    "`fiscal_year`, not both; `year` still reads a calendar year."
)


def _one_year(year, fiscal_year) -> None:
    if year is not None and fiscal_year is not None:
        raise HTTPException(
            status_code=422,
            detail="Give year (a calendar year) or fiscal_year, not both.",
        )


def _kept_monthly_by_fiscal_year(cal, basis) -> None:
    """On a period calendar a fiscal year is read by period: the monthly
    budgets kept from before the calendar changed go by calendar year."""
    if cal.is_weeks and basis == "month":
        raise HTTPException(
            status_code=422,
            detail="Monthly budgets entered before the fiscal calendar "
            "changed are read by calendar year: give year, not fiscal_year.",
        )


def _months_filter(slots):
    """Budget rows in these (year, month) slots."""
    by_year: dict = {}
    for y, m in slots:
        by_year.setdefault(y, []).append(m)
    return or_(
        *(and_(Budget.year == y, Budget.month.in_(ms)) for y, ms in by_year.items())
    )


def _slot(db: Session, item: BudgetCreate, cal=None):
    """The row a budget amount is saved to: the account's month of the
    year, or its period (#1504). Refused with a sentence when the slot does
    not fit the company's fiscal calendar (budget_periods.slot_problem)."""
    cal = cal or fiscal_calendar(db)
    problem = budget_periods.slot_problem(cal, item.year, item.month, item.period)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    q = db.query(Budget).filter(
        Budget.account_id == item.account_id, Budget.year == item.year
    )
    if item.period is not None:
        return q.filter(Budget.period == item.period).first()
    return q.filter(Budget.month == item.month).first()


@router.get("", response_model=list[BudgetResponse], response_model_exclude_none=True)
def list_budgets(
    year: int = Query(default=None),
    fiscal_year: int = Query(default=None, description=FISCAL_YEAR_HELP),
    account_id: int = Query(default=None),
    basis: str = Query(
        default=None,
        description="month: the monthly budgets only; period: the budgets by "
        "fiscal period only (#1504). Left out, both. A row by period has "
        "`period` and no `month`, and its `year` is the fiscal year's name "
        "(FY2026 is 2026).",
    ),
    db: Session = Depends(get_db),
):
    """Budget amounts, one row per account and month (Months fiscal
    calendar) or per account and fiscal period (a period fiscal calendar).
    GET /api/budgets/calendar says which the company enters and the year's
    periods. With `fiscal_year` on Months (#1517), the fiscal year's twelve
    months in fiscal order, each row keeping its own calendar `year` and
    `month`."""
    _check_basis(basis)
    _one_year(year, fiscal_year)
    q = db.query(Budget)
    if fiscal_year is not None:
        cal = fiscal_calendar(db)
        _kept_monthly_by_fiscal_year(cal, basis)
        if cal.is_weeks:
            year, basis = fiscal_year, "period"
        else:
            if basis == "period":
                _no_periods_on_months()
            slots = budget_periods.fiscal_months(cal, fiscal_year)
            q = q.filter(_months_filter(slots))
            if account_id:
                q = q.filter(Budget.account_id == account_id)
            order = {slot: n for n, slot in enumerate(slots)}
            return sorted(
                q.all(), key=lambda b: (b.account_id, order[(b.year, b.month)])
            )
    if year:
        q = q.filter(Budget.year == year)
    if account_id:
        q = q.filter(Budget.account_id == account_id)
    if basis == "month":
        q = q.filter(Budget.month.isnot(None))
    elif basis == "period":
        q = q.filter(Budget.period.isnot(None))
    return q.order_by(Budget.account_id, Budget.month, Budget.period).all()


def _no_periods_on_months() -> None:
    raise HTTPException(
        status_code=422,
        detail="Budgets by fiscal period need a period fiscal calendar, and "
        "this company's fiscal year is in months.",
    )


@router.get("/calendar")
def budget_calendar(
    year: int = Query(
        default=None,
        description="The year: a calendar year on Months, the fiscal year's "
        "name on a period calendar (FY2026 is 2026). Left out, this year.",
    ),
    fiscal_year: int = Query(
        default=None,
        description="The fiscal year by its name (FY2027 is 2027, #1517). On "
        "Months the answer adds the year's `label`, dates, `sentence` and its "
        "twelve `months` in fiscal order, each with the calendar `year` and "
        "`month` it is stored under; on a period calendar it is `year`.",
    ),
    db: Session = Depends(get_db),
):
    """How this company's budgets are entered (#1504): `basis` month (twelve
    calendar months, the Months fiscal calendar) or period (one amount per
    fiscal period). On a period calendar, the fiscal year's `periods` (name,
    dates, weeks, quarter), whether it `has_quarters`, and `monthly_years`:
    the years holding monthly budgets entered before the calendar changed,
    kept as entered and readable with basis=month."""
    _one_year(year, fiscal_year)
    cal = fiscal_calendar(db)
    if fiscal_year is not None and cal.is_weeks:
        year = fiscal_year
    if year is None and fiscal_year is None:
        today = date.today()
        year = budget_periods.year_of(cal, today) if cal.is_weeks else today.year
    monthly = sorted(
        {
            y
            for (y,) in db.query(Budget.year)
            .filter(Budget.month.isnot(None))
            .distinct()
        }
    )
    if fiscal_year is not None and not cal.is_weeks:
        return budget_periods.fiscal_months_answer(cal, fiscal_year, monthly)
    return budget_periods.calendar_answer(cal, year, monthly)


@router.post(
    "", response_model=BudgetResponse, status_code=201, response_model_exclude_none=True
)
def create_budget(data: BudgetCreate, db: Session = Depends(get_db)):
    """Set one account's budget for a month (Months fiscal calendar) or a
    fiscal period (a period fiscal calendar, #1504) of a year."""
    existing = _slot(db, data)
    if existing:
        existing.amount = data.amount
        db.commit()
        db.refresh(existing)
        return existing
    budget = Budget(**data.model_dump())
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


@router.post("/bulk")
def bulk_upsert(items: list[BudgetCreate], db: Session = Depends(get_db)):
    """Batch upsert budget entries: each a month (Months fiscal calendar)
    or a fiscal period (a period fiscal calendar, #1504). One entry that
    does not fit the calendar refuses the batch, and nothing is saved."""
    cal = fiscal_calendar(db)
    for n, item in enumerate(items, start=1):
        problem = budget_periods.slot_problem(cal, item.year, item.month, item.period)
        if problem:
            raise HTTPException(
                status_code=422,
                detail=problem if len(items) == 1 else f"Entry {n}: {problem}",
            )
    count = 0
    for item in items:
        existing = _slot(db, item, cal)
        if existing:
            existing.amount = item.amount
        else:
            db.add(Budget(**item.model_dump()))
        count += 1
    db.commit()
    return {"saved": count}


COLUMNS = ("month", "period", "quarter")


def _variance_columns(db: Session, basis, columns):
    """(calendar, basis, columns) for Budget vs Actual, or a 422 sentence
    when the choice does not fit the company's fiscal calendar (#1504), as
    the Profit & Loss refuses its column choices."""
    _check_basis(basis)
    if columns is not None and columns not in COLUMNS:
        raise HTTPException(
            status_code=422, detail="columns is month, period or quarter."
        )
    cal = fiscal_calendar(db)
    if not cal.is_weeks:
        if basis == "period" or columns in ("period", "quarter"):
            raise HTTPException(
                status_code=422,
                detail="Budgets by fiscal period need a period fiscal calendar, "
                "and this company's fiscal year is in months: Budget vs Actual "
                "is by month.",
            )
        return cal, "month", "month"
    basis = basis or "period"
    if basis == "month":
        if columns not in (None, "month"):
            raise HTTPException(
                status_code=422,
                detail="Monthly budgets are compared by calendar month.",
            )
        return cal, "month", "month"
    columns = columns or "period"
    if columns == "month":
        raise HTTPException(
            status_code=422,
            detail="A budget by fiscal period is compared by period or by "
            "quarter, not by calendar month.",
        )
    if columns == "quarter" and not cal.has_quarters:
        raise HTTPException(
            status_code=422,
            detail="Quarter columns are not available: this company's fiscal "
            "calendar is 13 four-week periods, which has no quarters. Choose "
            "Period.",
        )
    return cal, "period", columns


def _signed(info: dict, amount):
    """Actual as the budget reads it: debit less credit for expense and
    cost of goods (positive = spent), flipped for income, liability and
    equity (positive = earned)."""
    if info.get("type") in ("income", "liability", "equity"):
        return -amount
    return amount


@router.get("/variance")
def budget_variance(
    year: int = Query(
        default=None,
        description="The calendar year on Months (or, on a period fiscal "
        "calendar, the fiscal year's name). Give `year` or `fiscal_year`.",
    ),
    fiscal_year: int = Query(default=None, description=FISCAL_YEAR_HELP),
    basis: str = Query(
        default=None,
        description="On a period fiscal calendar (#1504): period (the "
        "default) compares the budget by fiscal period for the fiscal year "
        "named `year`; month reads the monthly budgets entered before the "
        "calendar changed, for calendar year `year`. On Months, month only.",
    ),
    columns: str = Query(
        default=None,
        description="A budget by period: period (the default) or quarter (a "
        "scheme with quarters; 13 four-week periods has none).",
    ),
    db: Session = Depends(get_db),
):
    """Budget vs actual per account: by calendar month for a calendar year
    on the Months fiscal calendar (each account's `months`), or by fiscal
    period or quarter for a fiscal year on a period fiscal calendar (#1504:
    `columns` heads each account's `cells`). A period's budget is compared
    with the actuals dated in that period; a quarter sums its three periods;
    the totals sum the year's periods. Nothing is prorated. With
    `fiscal_year` on Months (#1517), the fiscal year's twelve months in
    fiscal order (`columns`), each month's budget beside that month's
    actuals, the totals the twelve months."""
    _one_year(year, fiscal_year)
    if year is None and fiscal_year is None:
        raise HTTPException(
            status_code=422,
            detail="Give the year: year (a calendar year) or fiscal_year.",
        )
    if fiscal_year is not None:
        _kept_monthly_by_fiscal_year(fiscal_calendar(db), basis)
    cal, basis, columns = _variance_columns(db, basis, columns)
    if fiscal_year is not None:
        if cal.is_weeks:
            year = fiscal_year
        else:
            return _fiscal_months_variance(db, cal, fiscal_year)
    if basis == "period":
        return _period_variance(db, cal, year, columns)
    data = _monthly_variance(db, year)
    if cal.is_weeks:
        data["basis"] = "month"
        data["note"] = MONTHLY_NOTE.format(
            year=year, scheme=budget_periods.fc.SCHEME_NAMES[cal.scheme]
        )
    return data


# what a period company is told about its monthly budgets (#1504)
MONTHLY_NOTE = (
    "Monthly budgets for January to December {year}, entered before this "
    "company's fiscal calendar changed to {scheme}. They are kept as "
    "entered, by calendar month, and are not converted into periods."
)


def _period_variance(db: Session, cal, year: int, columns: str) -> dict:
    """Budget vs Actual for the period fiscal year named ``year``: each
    account's budget by period beside the actuals dated in the period (or
    by quarter, three periods each), with the year's totals."""
    from decimal import Decimal

    start, end = budget_periods.year_bounds(cal, year)
    periods = budget_periods.year_periods(cal, year)
    label = budget_periods.fc.year_label(start, end)
    head = {
        "year": year,
        "label": label,
        "basis": "period",
        "columns_by": columns,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "sentence": budget_periods.fc.describe_year(cal, end),
    }
    if columns == "quarter":
        spans = [
            {
                "key": f"q{n}",
                "name": f"Q{n}",
                "number": n,
                "start_date": qs.isoformat(),
                "end_date": qe.isoformat(),
                "dates": budget_periods.span_words(qs, qe),
                "periods": [p.number for p in periods if p.quarter == n],
            }
            for n, qs, qe in budget_periods.fc.quarters(cal, end)
        ]
    else:
        spans = [
            {
                "key": f"p{p.number}",
                **budget_periods.period_entry(p),
                "periods": [p.number],
            }
            for p in periods
        ]
    head["columns"] = spans

    budget_map: dict = {}
    for b in (
        db.query(Budget).filter(Budget.year == year, Budget.period.isnot(None)).all()
    ):
        budget_map.setdefault(b.account_id, {})[b.period] = Decimal(str(b.amount or 0))
    account_ids = list(budget_map)
    if not account_ids:
        return {**head, "accounts": []}
    account_info = {
        a.id: {"name": a.name, "number": a.account_number, "type": a.account_type.value}
        for a in db.query(Account).filter(Account.id.in_(account_ids)).all()
    }
    # actuals by account and day across the year, put in their period
    by_day = (
        db.query(
            TransactionLine.account_id,
            Transaction.date,
            sqlfunc.sum(TransactionLine.debit - TransactionLine.credit),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id.in_(account_ids))
        .filter(Transaction.date >= start, Transaction.date <= end)
        .group_by(TransactionLine.account_id, Transaction.date)
        .all()
    )
    actual_map: dict = {}
    for acct_id, on, amount in by_day:
        on = on if isinstance(on, date) else date.fromisoformat(str(on)[:10])
        number = next(p.number for p in periods if p.start <= on <= p.end)
        cell = actual_map.setdefault(acct_id, {})
        cell[number] = cell.get(number, Decimal("0")) + Decimal(str(amount or 0))

    paths = _account_paths(db)
    result = []
    for acct_id in account_ids:
        info = account_info.get(acct_id, {})
        cells = []
        for span in spans:
            budget = sum(
                (budget_map[acct_id].get(n, Decimal("0")) for n in span["periods"]),
                Decimal("0"),
            )
            actual = _signed(
                info,
                sum(
                    (
                        actual_map.get(acct_id, {}).get(n, Decimal("0"))
                        for n in span["periods"]
                    ),
                    Decimal("0"),
                ),
            )
            cells.append(
                {
                    "key": span["key"],
                    "budget": float(budget),
                    "actual": float(round(actual, 2)),
                    "variance": float(round(budget - actual, 2)),
                }
            )
        result.append(
            {
                "account_id": acct_id,
                "account_name": info.get("name", ""),
                "account_path": paths.get(acct_id) or info.get("name", ""),
                "account_number": info.get("number", ""),
                "account_type": info.get("type", ""),
                "cells": cells,
                "total_budget": float(
                    sum((Decimal(str(c["budget"])) for c in cells), Decimal("0"))
                ),
                "total_actual": float(
                    sum((Decimal(str(c["actual"])) for c in cells), Decimal("0"))
                ),
                "total_variance": float(
                    sum((Decimal(str(c["variance"])) for c in cells), Decimal("0"))
                ),
            }
        )
    return {**head, "accounts": result}


def _monthly_variance(db: Session, year: int) -> dict:
    """Compare budget vs actual TransactionLine sums per account per month
    (the monthly budgets: every budget on the Months fiscal calendar), for
    calendar year ``year``: the answer it always gave."""
    slots = [(year, m) for m in range(1, 13)]
    return {"year": year, "accounts": _months_variance(db, slots, dated=False)}


def _fiscal_months_variance(db: Session, cal, fiscal_year: int) -> dict:
    """Budget vs Actual for the months fiscal year named ``fiscal_year``
    (#1517): its twelve stored months in fiscal order, each month's budget
    beside the actuals dated in that month, the totals the twelve months."""
    slots = budget_periods.fiscal_months(cal, fiscal_year)
    start, end = budget_periods.months_year_bounds(cal, fiscal_year)
    return {
        "fiscal_year": fiscal_year,
        "label": budget_periods.fc.year_label(start, end),
        "basis": "month",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "sentence": budget_periods.fc.describe_year(cal, end),
        "columns": [budget_periods.month_entry(y, m) for y, m in slots],
        "accounts": _months_variance(db, slots, dated=True),
    }


def _months_variance(db: Session, slots: list, dated: bool) -> list:
    """Each budgeted account's budget, actual and variance for the stored
    (year, month) ``slots``, in their order, and its totals. ``dated`` puts
    each month's calendar `year` beside its `month` (a fiscal year, #1517)."""
    from calendar import monthrange

    # the monthly budgets in the slots
    wanted = set(slots)
    budgets = (
        db.query(Budget)
        .filter(Budget.year.in_({y for y, _ in slots}), Budget.month.isnot(None))
        .all()
    )
    budget_map = {}
    for b in budgets:
        if (b.year, b.month) in wanted:
            budget_map.setdefault(b.account_id, {})[(b.year, b.month)] = float(b.amount)

    # Get all account IDs with budgets
    account_ids = list(budget_map.keys())
    if not account_ids:
        return []

    accounts = db.query(Account).filter(Account.id.in_(account_ids)).all()
    account_info = {
        a.id: {"name": a.name, "number": a.account_number, "type": a.account_type.value}
        for a in accounts
    }

    # Get actual amounts per account per month, dated in the slots
    first_y, first_m = slots[0]
    last_y, last_m = slots[-1]
    actuals = (
        db.query(
            TransactionLine.account_id,
            sqlfunc.extract("year", Transaction.date).label("year"),
            sqlfunc.extract("month", Transaction.date).label("month"),
            sqlfunc.sum(TransactionLine.debit - TransactionLine.credit),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id.in_(account_ids))
        .filter(Transaction.date >= date(first_y, first_m, 1))
        .filter(Transaction.date <= date(last_y, last_m, monthrange(last_y, last_m)[1]))
        .group_by(
            TransactionLine.account_id,
            sqlfunc.extract("year", Transaction.date),
            sqlfunc.extract("month", Transaction.date),
        )
        .all()
    )

    paths = _account_paths(db)
    actual_map = {}
    for acct_id, y, month, amount in actuals:
        actual_map.setdefault(acct_id, {})[(int(y), int(month))] = float(amount)

    result = []
    for acct_id in account_ids:
        info = account_info.get(acct_id, {})
        months = []
        for y, m in slots:
            budget_amt = budget_map.get(acct_id, {}).get((y, m), 0)
            actual_amt = actual_map.get(acct_id, {}).get((y, m), 0)
            # For expense/cogs accounts, actual is debit-credit (positive = spent)
            # For income accounts, actual is debit-credit (negative = earned), flip sign
            if info.get("type") in ("income", "liability", "equity"):
                actual_amt = -actual_amt
            months.append(
                {
                    **({"year": y} if dated else {}),
                    "month": m,
                    "budget": budget_amt,
                    "actual": round(actual_amt, 2),
                    "variance": round(budget_amt - actual_amt, 2),
                }
            )
        result.append(
            {
                "account_id": acct_id,
                "account_name": info.get("name", ""),
                "account_path": paths.get(acct_id) or info.get("name", ""),
                "account_number": info.get("number", ""),
                "account_type": info.get("type", ""),
                "months": months,
                "total_budget": sum(m["budget"] for m in months),
                "total_actual": sum(m["actual"] for m in months),
                "total_variance": sum(m["variance"] for m in months),
            }
        )
    return result


# ── Print pages (NEW-208, #702) ──────────────────────────────────────────
# The desktop app has no print menu, so a page's Print button opens one of
# these in a window of its own, as a report's Print does (#683): the
# report PDF's template and stylesheet, landscape, the month row at the top
# of every page, and the print dialog on load.

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
# the accounts the Budgets page has a row for (budgets.js)
BUDGET_TYPES = ("expense", "income", "cogs")


def _account_paths(db: Session) -> dict:
    """{id: "Payroll Expenses: Taxes"}: each account by its path from the
    top parent down, as the reports name it. A QuickBooks import names a
    sub-account by its leaf, and "Taxes" alone does not say whose (#813)."""
    from app.services.statement_layout import account_chart, account_path

    chart = account_chart(db)
    return {aid: account_path(chart, aid) for aid in chart}


def _account_words(db: Session, name: str, number, sep: str) -> str:
    """The account as the page names it: its number first when the company
    uses numbers (accountLabel in utils.js)."""
    from app.services.settings_service import use_account_numbers

    if number and use_account_numbers(db):
        return sep.join([str(number), name or ""])
    return name or ""


def _print_response(db: Session, section: dict) -> HTMLResponse:
    from app.routes._print import print_html
    from app.services.pdf_service import render_report_html
    from app.services.settings_service import get_all_settings

    html_str = render_report_html([section], get_all_settings(db), landscape=True)
    return HTMLResponse(content=print_html(html_str))


@router.get("/print", response_class=HTMLResponse)
def print_budgets(
    year: int = Query(default=None),
    fiscal_year: int = Query(default=None, description=FISCAL_YEAR_HELP),
    account_id: int = Query(default=None),
    basis: str = Query(default=None),
    db: Session = Depends(get_db),
):
    """The Budgets sheet for a year, as a page that opens the print dialog:
    every account the page has a row for, its twelve months, or on a
    period fiscal calendar its fiscal periods and the year's total (#1504;
    basis=month prints the monthly budgets entered before the calendar
    changed). No year is this year's sheet. With `fiscal_year` on Months
    (#1517), the fiscal year's twelve months in fiscal order, each headed
    with its calendar year, and the year's total."""
    from app.routes.accounts import list_accounts
    from app.routes.reports.financial import _money

    _check_basis(basis)
    _one_year(year, fiscal_year)
    cal = fiscal_calendar(db)
    if fiscal_year is not None:
        _kept_monthly_by_fiscal_year(cal, basis)
        if cal.is_weeks:
            year = fiscal_year
        else:
            if basis == "period":
                _no_periods_on_months()
            return _print_fiscal_months(db, cal, fiscal_year, account_id)
    by_period = cal.is_weeks and basis != "month"
    if basis == "period" and not cal.is_weeks:
        raise HTTPException(
            status_code=422,
            detail="Budgets by fiscal period need a period fiscal calendar, "
            "and this company's fiscal year is in months.",
        )
    if year is None:
        year = (
            budget_periods.year_of(cal, date.today())
            if by_period
            else date.today().year
        )
    accounts = [a for a in list_accounts(db=db) if a.account_type in BUDGET_TYPES]
    if account_id:
        accounts = [a for a in accounts if a.id == account_id]
    amounts: dict = {}
    rows_basis = "period" if by_period else ("month" if cal.is_weeks else None)
    for b in list_budgets(
        year=year, fiscal_year=None, account_id=account_id, basis=rows_basis, db=db
    ):
        amounts.setdefault(b.account_id, {})[
            b.period if by_period else b.month
        ] = b.amount
    slots = (
        [p.number for p in budget_periods.year_periods(cal, year)]
        if by_period
        else list(range(1, 13))
    )
    paths = _account_paths(db)
    rows = []
    for a in accounts:
        mine = amounts.get(a.id, {})
        cells = [_money(mine[m]) if mine.get(m) else "" for m in slots]
        if by_period:
            total = sum((mine.get(m) or 0 for m in slots), 0)
            cells.append(_money(total) if total else "")
        rows.append(
            {
                "cells": [
                    _account_words(db, paths.get(a.id) or a.name, a.account_number, " ")
                ]
                + cells
            }
        )
    if by_period:
        start, end = budget_periods.year_bounds(cal, year)
        period = (
            f"{budget_periods.fc.year_label(start, end)}: "
            + budget_periods.span_words(start, end)
        )
        columns = ["Account"] + [f"Period {m}" for m in slots] + ["Total"]
    else:
        period = str(year)
        if cal.is_weeks:
            period += " by month, entered before the fiscal calendar changed"
        columns = ["Account"] + MONTHS
    return _print_response(
        db,
        {
            "title": "Budgets",
            "period": period,
            "columns": columns,
            "rows": rows,
            "note": None if rows else "No budgetable accounts found.",
        },
    )


def _print_fiscal_months(
    db: Session, cal, fiscal_year: int, account_id
) -> HTMLResponse:
    """The Budgets sheet for a months fiscal year by its name (#1517)."""
    from app.routes.accounts import list_accounts
    from app.routes.reports.financial import _money

    accounts = [a for a in list_accounts(db=db) if a.account_type in BUDGET_TYPES]
    if account_id:
        accounts = [a for a in accounts if a.id == account_id]
    amounts: dict = {}
    for b in list_budgets(
        year=None, fiscal_year=fiscal_year, account_id=account_id, basis=None, db=db
    ):
        amounts.setdefault(b.account_id, {})[(b.year, b.month)] = b.amount
    slots = budget_periods.fiscal_months(cal, fiscal_year)
    paths = _account_paths(db)
    rows = []
    for a in accounts:
        mine = amounts.get(a.id, {})
        cells = [_money(mine[s]) if mine.get(s) else "" for s in slots]
        total = sum((mine.get(s) or 0 for s in slots), 0)
        rows.append(
            {
                "cells": [
                    _account_words(db, paths.get(a.id) or a.name, a.account_number, " ")
                ]
                + cells
                + [_money(total) if total else ""]
            }
        )
    start, end = budget_periods.months_year_bounds(cal, fiscal_year)
    return _print_response(
        db,
        {
            "title": "Budgets",
            "period": f"{budget_periods.fc.year_label(start, end)}: "
            + budget_periods.span_words(start, end),
            "columns": ["Account"]
            + [budget_periods.month_entry(y, m)["label"] for y, m in slots]
            + ["Total"],
            "rows": rows,
            "note": None if rows else "No budgetable accounts found.",
        },
    )


@router.get("/variance/print", response_class=HTMLResponse)
def print_budget_variance(
    year: int = Query(default=None),
    fiscal_year: int = Query(default=None, description=FISCAL_YEAR_HELP),
    basis: str = Query(default=None),
    columns: str = Query(default=None),
    db: Session = Depends(get_db),
):
    """Budget vs Actual for a year, as its dialog shows it, as a page that
    opens the print dialog: each account's Budget, Actual and Variance by
    month with the total, or on a period fiscal calendar by fiscal period
    or quarter (#1504), or with `fiscal_year` on Months by the fiscal year's
    twelve months in fiscal order (#1517)."""
    from app.routes.reports.financial import _money

    data = budget_variance(
        year=year, fiscal_year=fiscal_year, basis=basis, columns=columns, db=db
    )
    by_period = data.get("basis") == "period"
    by_fiscal = "fiscal_year" in data and not by_period
    if by_period:
        heads = [c["name"] for c in data["columns"]]
    elif by_fiscal:
        heads = [c["label"] for c in data["columns"]]
    else:
        heads = MONTHS
    rows = []
    for acct in data["accounts"]:
        cells = acct["cells"] if by_period else acct["months"]
        rows.append(
            {
                "cells": [
                    _account_words(
                        db, acct["account_path"], acct["account_number"], " — "
                    )
                ]
                + [""] * (len(heads) + 1),
                "style": "group",
            }
        )
        for label, key in (
            ("Budget", "budget"),
            ("Actual", "actual"),
            ("Variance", "variance"),
        ):
            rows.append(
                {
                    "cells": [label]
                    + [_money(m[key]) for m in cells]
                    + [_money(acct["total_" + key])],
                    "indent": 1,
                    **({"style": "subtotal"} if key == "variance" else {}),
                }
            )
    if by_period or by_fiscal:
        period = f"{data['label']}: " + budget_periods.span_words(
            date.fromisoformat(data["start_date"]), date.fromisoformat(data["end_date"])
        )
    else:
        period = str(year)
        if data.get("basis") == "month":
            period += " by month, entered before the fiscal calendar changed"
    return _print_response(
        db,
        {
            "title": "Budget vs Actual",
            "period": period,
            "columns": [""] + heads + ["Total"],
            "rows": rows,
            "note": (
                None if rows else "No budgets set for this year. Enter budgets first."
            ),
        },
    )
