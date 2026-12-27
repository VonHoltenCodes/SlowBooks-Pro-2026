"""The Financial Statements Pack's statements beside an earlier period, its
statement of changes in equity and its notes page (#1459).

The pack route (financial.financial_statements_pdf) draws its pages from
here when the accountant chose a comparison, the statement of changes in
equity, or wrote notes. Every figure is read the way the statements read
it: the Profit & Loss and the Balance Sheet beside an earlier period are
the reports' own prior-year pairing (_pl_with_prior, _bs_with_prior) fed
the dates chosen; the prior period's dates are fiscal_ranges'
prior_period_range, the prior year's the reports' own _prior_year_range.

The statement of changes in equity (changes_in_equity) starts from the
Balance Sheet's total equity the day before the period and ends on its
total equity at the end date, so it ties to the Balance Sheet to the cent;
between them, the period's net income as the Profit & Loss has it, and the
equity accounts' own entries of the period, each entry once by what it
did to total equity (see _equity_entries).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func as sqlfunc
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.transactions import Transaction, TransactionLine
from app.routes.reports.financial import (
    RETAINED_EARNINGS_NUMBER,
    _bs_layout,
    _bs_period,
    _bs_with_prior,
    _chart_index,
    _money,
    _name_prior_years,
    _pl_layout,
    _pl_period,
    _pl_with_prior,
    _prior_year_range,
)
from app.services import cash_basis

# what the comparison column is headed, by the choice (the reports call
# theirs Prior Year, financial._compare_columns)
COMPARE_LABELS = {"prior_period": "Prior Period", "prior_year": "Prior Year"}

CHANGES_TITLE = "Statement of Changes in Equity"


def compare_range(db: Session, kind: str, start: date, end: date):
    """The dates the comparison column reads: the period of the same length
    just before (prior_period: what the report window's Prev steps to), or
    the reports' own prior year (prior_year). None for none."""
    if kind == "prior_year":
        return _prior_year_range(db, start, end)
    if kind == "prior_period":
        from app.services import fiscal_ranges
        from app.services.fiscal_year import fiscal_calendar

        return fiscal_ranges.prior_period_range(fiscal_calendar(db), start, end)
    return None


def pl_compared(db: Session, start, end, prior, basis: str, label: str) -> dict:
    """The Profit & Loss for start..end beside the `prior` dates', laid out
    as the P&L report lays out its prior-year comparison."""
    chart = _chart_index(db)

    def period(lo, hi):
        return _pl_period(db, lo, hi, None, None, "number", False, chart, basis)

    data = _pl_with_prior(db, period(start, end), period(*prior), "number", chart)
    data["prior"]["label"] = label
    return _pl_layout(db, data, chart)


def bs_compared(db: Session, as_of, prior_as_of, basis: str, t, label: str) -> dict:
    """The Balance Sheet on `as_of` beside `prior_as_of`'s, as the Balance
    Sheet report lays out its prior-year comparison."""
    chart = _chart_index(db)

    def period(day):
        return _bs_period(db, day, "number", t, chart, basis)

    data = _bs_with_prior(db, period(as_of), period(prior_as_of), "number", chart)
    data["prior"]["label"] = label
    return _bs_layout(db, _name_prior_years(data, t), chart)


# ── the statement of changes in equity ───────────────────────────────────


def _family(settings: dict) -> str:
    """The equity family the company's return puts it in (the chart's
    seed, app/seed/chart_of_accounts.equity_family)."""
    from app.seed.chart_of_accounts import equity_family
    from app.services.settings_service import entity_info

    return equity_family(entity_info(settings).get("return_form"))


# The lines for what the owners put in and took out, by the company's
# equity family (the accounts the chart seeds it with): a sole proprietor
# draws, a partnership and a corporation distribute.
_OWNER_WORDS = {
    "sole_proprietor": ("Owner contributions", "Owner draws"),
    "partnership": ("Partner contributions", "Partner distributions"),
    "corporation": ("Capital contributions", "Shareholder distributions"),
    "": ("Contributions", "Draws and distributions"),
}


def _equity_entries(db: Session, start: date, end: date, basis: str):
    """What the period's entries on equity accounts did to total equity:
    (contributions, draws, other), each a Decimal, draws as a positive
    figure taken away.

    Each entry counts once, by the sum of its lines on equity accounts
    (credit less debit). An entry that only moves an amount between equity
    accounts (closing a draw account into capital, a nonprofit's release
    from restriction) sums to nothing and changes nothing. One that touches
    the retained earnings account (3200, a closing or a correction of an
    earlier year) is "other". Any other entry is a contribution when it
    adds to equity and a draw or distribution when it takes from it. The
    entries are read on the pack's basis, as the Balance Sheet reads
    them."""
    retained = (
        db.query(Account.id)
        .filter(Account.account_number == RETAINED_EARNINGS_NUMBER)
        .filter(Account.account_type == AccountType.EQUITY)
        .scalar()
    )
    rows = (
        db.query(
            Transaction.id,
            TransactionLine.account_id,
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.credit), 0),
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.debit), 0),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, TransactionLine.account_id == Account.id)
        .filter(Account.account_type == AccountType.EQUITY)
        .filter(Transaction.date >= start, Transaction.date <= end)
        .group_by(Transaction.id, TransactionLine.account_id)
        .execution_options(**cash_basis.reading(basis))
        .all()
    )
    entries: dict[int, list] = {}
    for txn_id, account_id, credit, debit in rows:
        entry = entries.setdefault(txn_id, [Decimal("0"), False])
        entry[0] += Decimal(str(credit)) - Decimal(str(debit))
        entry[1] = entry[1] or (retained is not None and account_id == retained)
    contributions = draws = other = Decimal("0")
    for net, on_retained in entries.values():
        if not net:
            continue
        if on_retained:
            other += net
        elif net > 0:
            contributions += net
        else:
            draws -= net
    return contributions, draws, other


def changes_in_equity(
    db: Session, start: date, end: date, basis: str, t, settings: dict
) -> dict:
    """One period's statement of changes in equity (net assets for a
    nonprofit). `opening` is the Balance Sheet's total equity on the day
    before `start` and `closing` its total equity on `end` (the computed
    net income lines included, as _bs_period adds them); `net_income` the
    Profit & Loss's net income for the period; contributions, draws and
    other the equity accounts' entries of the period (_equity_entries).
    opening + net_income + contributions - draws + other is closing.

    A nonprofit has no owners: what its entries put on or took off net
    assets directly is one line, other changes in net assets."""
    chart = _chart_index(db)
    opening = _bs_period(db, start - timedelta(days=1), "number", t, chart, basis)
    closing = _bs_period(db, end, "number", t, chart, basis)
    pl = _pl_period(db, start, end, None, None, "number", False, chart, basis)
    contributions, draws, other = _equity_entries(db, start, end, basis)
    if t.is_nonprofit:
        other += contributions - draws
        contributions = draws = Decimal("0")
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "basis": basis,
        "opening": opening["total_equity"],
        "net_income": pl["net_income"],
        "contributions": float(contributions),
        "draws": float(draws),
        "other": float(other),
        "closing": closing["total_equity"],
        "words": _OWNER_WORDS.get(_family(settings), _OWNER_WORDS[""]),
    }


def changes_section(data: dict, t, prior: dict | None = None, label="") -> dict:
    """The statement of changes in equity for the PDF: equity at the start,
    the period's net income, what the owners put in and took out (a draw
    printed as a negative figure, so the column adds up), any other change
    and equity at the end. With `prior` (the same statement for the
    comparison's period) a column of its figures beside, headed `label`.
    A line with nothing in any column is left out; net income never is."""
    p = prior or {}
    equity = t("Equity")
    contributed, drawn = data["words"]

    def money(key, sign=1):
        cells = [_money(sign * (data[key] or 0))]
        if prior:
            cells.append(_money(sign * (p.get(key) or 0)))
        return cells

    def has(key):
        return any(abs(d.get(key) or 0) >= 0.005 for d in (data, p))

    rows = [{"cells": [f"{equity}, beginning of period"] + money("opening")}]
    rows.append({"cells": [t("Net Income")] + money("net_income"), "indent": 1})
    if has("contributions"):
        rows.append({"cells": [contributed] + money("contributions"), "indent": 1})
    if has("draws"):
        rows.append({"cells": [drawn] + money("draws", -1), "indent": 1})
    if has("other"):
        words = (
            "Other changes in net assets"
            if t.is_nonprofit
            else "Other changes in retained earnings"
        )
        rows.append({"cells": [words] + money("other"), "indent": 1})
    rows.append(
        {
            "cells": [f"{equity}, end of period"] + money("closing"),
            "style": "grand-total",
        }
    )
    period = f"{data['start_date']} — {data['end_date']}"
    if prior:
        period += f" · compared with {prior['start_date']} — {prior['end_date']}"
    return {
        "title": t(CHANGES_TITLE),
        "period": period + cash_basis.basis_words(data.get("basis")),
        "columns": ["", "Current", label] if prior else ["", "Amount"],
        "rows": rows,
    }


def notes_section(paragraphs: list[str], start: date, end: date) -> dict:
    """The notes to the financial statements: the accountant's own text in
    paragraphs, a page with no table. Plain text, escaped by the page."""
    from app.services.statements_pack import NOTES_TITLE

    return {
        "title": NOTES_TITLE,
        "period": f"{start.isoformat()} — {end.isoformat()}",
        "columns": [],
        "rows": [],
        "paragraphs": paragraphs,
    }
