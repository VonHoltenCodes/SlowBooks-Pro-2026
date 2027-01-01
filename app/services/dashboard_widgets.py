# ============================================================================
# Dashboard widgets — one registry, one builder per card.
#
# The overview used to be one fixed data bundle drawn in one fixed order.
# Now each card is a widget with an id, a title, a size hint and a builder;
# the page asks for the ids in the user's layout and draws them in that
# order. Adding a card = adding a builder here plus a renderer in
# dashboard.js. Builders take a Session and return JSON-safe dicts.
# ============================================================================

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.bills import Bill, BillStatus
from app.models.contacts import Customer
from app.models.invoices import INVOICE_OPEN, Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.purchase_orders import POStatus, PurchaseOrder
from app.models.transactions import Transaction, TransactionLine
from app.services.accounting import _q

OPEN_BILL = (BillStatus.UNPAID, BillStatus.PARTIAL)


def _f(v) -> float:
    return float(v or 0)


def _owing():
    """Open invoices with money still owed. A $0.00 invoice made before
    2.18.0 (which starts one as paid) is still a draft or sent, so on an
    upgraded company it sat in the Overdue Invoices list at $0.00 and in
    the overdue count (2.18.0 gate, skytech N7). What makes an invoice
    overdue is a balance, not its status."""
    return (Invoice.status.in_(INVOICE_OPEN), Invoice.balance_due > 0)


def _bills_owing():
    """Open bills with money still owed (the payable side of _owing)."""
    return (Bill.status.in_(OPEN_BILL), Bill.balance_due > 0)


def _past_due(column):
    """Due before today — the local date, as the A/R Aging card and the
    days-overdue count read it. SQL's CURRENT_DATE is UTC in SQLite, so
    in a US evening an invoice due today was counted overdue already."""
    return column < date.today()


# ── builders ─────────────────────────────────────────────────────────────


def _ar_aging_totals(db: Session) -> dict:
    """The TOTAL row of the A/R Aging report as of today — the one source
    for both receivables cards, so they cannot disagree with each other or
    with the report."""
    from app.routes.reports.receivables import ar_aging_report

    return ar_aging_report(db, date.today())["totals"]


def _money(value) -> Decimal:
    return Decimal(str(value or 0))


def receivables(db: Session) -> dict:
    # What customers owe net of the credits they hold (unapplied payments,
    # credit memos), in home currency: the A/R Aging total and account 1100.
    # Summing invoice balances alone read $782.13 against a balance sheet of
    # $555.74 (explore 2.17.3, F17). The count is overdue invoices, the
    # documents themselves, and the card's label says so (#943, the owner's
    # call): a customer-named journal entry is in the total and on the A/R
    # Aging card, not in this count.
    total = _ar_aging_totals(db)["total"]
    overdue = (
        db.query(func.count(Invoice.id))
        .filter(*_owing(), _past_due(Invoice.due_date))
        .scalar()
    )
    # pledges apart from invoices (#952): a nonprofit's program-fee invoice
    # is an Invoice on its own face, and only a flagged pledge is a Pledge,
    # so the label names each kind it counts. Only a nonprofit has pledges
    # (#960): any other company reads every invoice as an invoice, flag or
    # not, as Books Check and the Overdue rows do.
    from app.services.terminology import terms_from_db

    pledges = 0
    if terms_from_db(db).is_nonprofit:
        pledges = (
            db.query(func.count(Invoice.id))
            .filter(*_owing(), _past_due(Invoice.due_date), Invoice.is_pledge.is_(True))
            .scalar()
        )
    return {
        "total": _f(total),
        "overdue_count": int(overdue or 0),
        "overdue_pledges": int(pledges or 0),
        "overdue_invoices": int(overdue or 0) - int(pledges or 0),
    }


def overdue_invoices(db: Session) -> dict:
    rows = (
        db.query(Invoice)
        .filter(*_owing(), _past_due(Invoice.due_date))
        .order_by(Invoice.due_date)
        .limit(5)
        .all()
    )
    count = (
        db.query(func.count(Invoice.id))
        .filter(*_owing(), _past_due(Invoice.due_date))
        .scalar()
    )
    today = date.today()
    from app.services.donor_documents import document_label
    from app.services.terminology import terms_from_db

    t = terms_from_db(db)
    return {
        "count": int(count or 0),
        "items": [
            {
                "id": i.id,
                "invoice_number": i.invoice_number,
                # the document's own face (#952): Invoice, Pledge, …
                "label": document_label(i, t),
                "customer": i.customer.name if i.customer else "",
                "balance_due": _f(i.balance_due),
                "days_overdue": (today - i.due_date).days if i.due_date else 0,
            }
            for i in rows
        ],
    }


def active_customers(db: Session) -> dict:
    return {
        "count": int(
            db.query(func.count(Customer.id)).filter(Customer.is_active).scalar() or 0
        )
    }


def payables(db: Session) -> dict:
    # What is owed net of vendor credits and unapplied bill-payment balances:
    # the A/P Aging report's TOTAL row, the same source the report page shows,
    # so the card can't disagree with it. Summing raw Bill.balance_due ignored
    # the credits the aging nets, reading high against a 2000 of less. The
    # import is local because ap_aging_report lives in a route module (as
    # _ar_aging_totals reaches ar_aging_report), which would otherwise cycle.
    from app.routes.reports.payables_tax import ap_aging_report

    total = ap_aging_report(db, date.today())["totals"]["total"]
    overdue = (
        db.query(func.count(Bill.id))
        .filter(*_bills_owing(), _past_due(Bill.due_date))
        .scalar()
    )
    return {"total": _f(total), "overdue_count": int(overdue or 0)}


def _bank_ledger_rows(db: Session) -> list[dict]:
    """Bank and card accounts with their ledger balances (issue #114: the
    register's stored balance is gone; the ledger is the number)."""
    from app.services.bank_register import gl_balances

    accounts = (
        db.query(Account)
        .filter(Account.bank_kind.isnot(None), Account.is_active)
        .order_by(Account.account_number)
        .all()
    )
    balances = gl_balances(db, [a.id for a in accounts])
    return [
        {
            "id": a.id,
            "name": a.name,
            "kind": a.bank_kind,
            "balance": _f(balances.get(a.id, 0)),
        }
        for a in accounts
    ]


def bank_balances(db: Session) -> dict:
    rows = _bank_ledger_rows(db)
    # cards are owed, not cash: the total is the bank side only
    return {
        "accounts": rows,
        "total": sum(r["balance"] for r in rows if r["kind"] == "bank"),
    }


def ar_aging(db: Session) -> dict:
    """The A/R Aging report's figures: what customers owe by age, the credits
    they hold, and the total — the report's TOTAL row, as of today.

    The card summed open invoice balances on its own, so it read "Current
    $323.56" beside a Total Receivables of $303.56: a $20.00 payment not
    yet applied to an invoice was in one figure and not the other (2.18.0
    gate, NEW-5). The report nets credits into Current; the card shows
    Current before them and the credits on their own line, as the report
    page does, so the buckets less the credits are the total."""
    t = _ar_aging_totals(db)
    credits = _money(t["unapplied_credits"])
    return {
        "current": float(_q(_money(t["current"]) + credits)),
        "d30": t["over_30"],
        "d60": t["over_60"],
        "d90": t["over_90"],
        "credits": float(credits),
        "total": t["total"],
    }


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


# ── a period calendar (#1504) ────────────────────────────────────────────
# On a 52/53-week calendar the cards that count by month count by the
# company's fiscal periods instead: Monthly Revenue, the P&L month card, the
# profit card's trend and the Balance Sheet Trend. Their data then carries
# "unit": "period", and each point names its period ("P6" under the bar,
# "Period 6, FY2026" in full). A company on months gets exactly the data it
# always got. Weekly Revenue stays on the calendar month's Sunday-Saturday
# weeks on every calendar.


def _calendar(db: Session):
    from app.services.fiscal_year import fiscal_calendar

    return fiscal_calendar(db)


def _period_point(p) -> dict:
    """What every period point carries: the short name drawn under a bar,
    the fiscal year, the full label and the period's dates."""
    from app.services import fiscal_calendar as fc

    return {
        "month": f"P{p.number}",
        "year": fc.year_label(p.year_start, p.year_end),
        "label": p.label,
        "start": p.start.isoformat(),
        "end": p.end.isoformat(),
    }


def _last_periods(cal, today: date) -> list:
    """The year's worth of periods ending with today's: as many as the
    company's year has (12 or 13), oldest first."""
    from app.services import fiscal_calendar as fc

    out = [fc.period_of(cal, today)]
    while len(out) < cal.period_count:
        out.append(fc.previous_period(cal, out[-1].start))
    out.reverse()
    return out


def _revenue_by_period(db: Session, cal, today: date) -> list[dict]:
    return [
        {
            **_period_point(p),
            "amount": float(_q(_money(_revenue_between(db, p.start, p.end)))),
        }
        for p in _last_periods(cal, today)
    ]


# The card's caption in construction mode, where a WIP schedule can be posted.
MONTHLY_REVENUE_WIP_NOTE = "Billed revenue by month; WIP adjustments are on the P&L"
# The same caption on a period calendar (#1504), whose bars are periods.
PERIOD_REVENUE_WIP_NOTE = "Billed revenue by period; WIP adjustments are on the P&L"
# Weekly Revenue leaves the WIP entries out the same way, and says so alike.
WEEKLY_REVENUE_WIP_NOTE = "Billed revenue by week; WIP adjustments are on the P&L"


def monthly_revenue(db: Session) -> dict:
    """Last 12 months of income from the ledger (not just invoices).

    The WIP schedule's as-of entry, its next-day reversal and the voids of
    both are left out (#805). The pair is right on a P&L by period, but on a
    quick look at revenue by month it read as a rise one month and a fall
    the next that nobody billed. A book with no WIP entry is unchanged."""
    from app.services.terminology import terms_from_db

    today = date.today()
    cal = _calendar(db)
    if cal.is_weeks:
        data = {"unit": "period", "months": _revenue_by_period(db, cal, today)}
        if terms_from_db(db).is_construction:
            data["note"] = PERIOD_REVENUE_WIP_NOTE
        return data
    out = []
    for i in range(11, -1, -1):
        year, month = today.year, today.month - i
        while month <= 0:
            month += 12
            year -= 1
        start, end = _month_bounds(year, month)
        out.append(
            {
                "month": start.strftime("%b"),
                "year": year,
                "amount": float(_q(_money(_revenue_between(db, start, end)))),
            }
        )
    data = {"months": out}
    if terms_from_db(db).is_construction:
        data["note"] = MONTHLY_REVENUE_WIP_NOTE
    return data


def _revenue_between(db: Session, start: date, end: date):
    """Income from the ledger dated start to end, both included: credit less
    debit on every income account, the WIP schedule's entries left out
    (#805). Monthly and Weekly Revenue both read it, so a month's weeks add
    up to its month."""
    from app.services.jobs_service import not_wip_entry

    return (
        db.query(
            func.coalesce(func.sum(TransactionLine.credit - TransactionLine.debit), 0)
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(Transaction.date >= start, Transaction.date <= end)
        .filter(Account.account_type == AccountType.INCOME)
        .filter(not_wip_entry())
        .scalar()
    )


def week_buckets(year: int, month: int) -> list[tuple[date, date]]:
    """The month's Sunday-to-Saturday weeks, each (first day, last day),
    clipped to the month: the first starts on the 1st and the last ends on
    the month's last day, whatever weekday those fall on."""
    first, last = _month_bounds(year, month)
    out = []
    start = first
    while start <= last:
        # weekday(): Monday 0 .. Sunday 6, so Saturday is 5
        end = min(start + timedelta(days=(5 - start.weekday()) % 7), last)
        out.append((start, end))
        start = end + timedelta(days=1)
    return out


def _week_label(start: date, end: date) -> str:
    if start == end:
        return f"{start.month}/{start.day}"
    return f"{start.month}/{start.day}-{end.month}/{end.day}"


def weekly_revenue(
    db: Session,
    year: int | None = None,
    month: int | None = None,
    today: date | None = None,
) -> dict:
    """This month's income by Sunday-to-Saturday week, read as Monthly
    Revenue reads it: every posting dated in the week counts, one dated
    later than today included, so the month's weeks add up to the month's
    Monthly Revenue bar. "current" marks the week today falls in, "future"
    a week not yet begun."""
    from app.services.terminology import terms_from_db

    today = today or date.today()
    year = year or today.year
    month = month or today.month
    weeks = []
    for start, end in week_buckets(year, month):
        weeks.append(
            {
                "label": _week_label(start, end),
                "start": start.isoformat(),
                "end": end.isoformat(),
                "amount": float(_q(_money(_revenue_between(db, start, end)))),
                "current": start <= today <= end,
                "future": start > today,
            }
        )
    data = {
        "year": year,
        "month": month,
        "month_name": date(year, month, 1).strftime("%b"),
        "weeks": weeks,
        "total": round(sum(w["amount"] for w in weeks), 2),
    }
    if terms_from_db(db).is_construction:
        data["note"] = WEEKLY_REVENUE_WIP_NOTE
    return data


def recent_invoices(db: Session) -> dict:
    from app.services.donor_documents import document_label
    from app.services.terminology import terms_from_db

    t = terms_from_db(db)
    rows = (
        db.query(Invoice)
        .filter(Invoice.status != InvoiceStatus.DRAFT)
        .order_by(Invoice.created_at.desc())
        .limit(5)
        .all()
    )
    return {
        "items": [
            {
                "id": i.id,
                "invoice_number": i.invoice_number,
                # the document's own face (#958), as the Overdue rows carry
                "label": document_label(i, t),
                "customer": i.customer.name if i.customer else "",
                "total": _f(i.total),
                "balance_due": _f(i.balance_due),
                "status": i.status.value,
                "date": i.date.isoformat(),
            }
            for i in rows
        ]
    }


def recent_payments(db: Session) -> dict:
    rows = db.query(Payment).order_by(Payment.created_at.desc()).limit(5).all()
    return {
        "items": [
            {
                "id": p.id,
                "customer": p.customer.name if getattr(p, "customer", None) else "",
                "amount": _f(p.amount),
                "date": p.date.isoformat(),
                "method": p.method,
            }
            for p in rows
        ]
    }


def _pl_for(db: Session, start: date, end: date) -> dict:
    rows = (
        db.query(
            Account.account_type,
            func.coalesce(func.sum(TransactionLine.debit), 0),
            func.coalesce(func.sum(TransactionLine.credit), 0),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(Transaction.date >= start, Transaction.date <= end)
        .filter(
            Account.account_type.in_(
                (AccountType.INCOME, AccountType.COGS, AccountType.EXPENSE)
            )
        )
        .group_by(Account.account_type)
        .all()
    )
    income = expenses = Decimal(0)
    for atype, dr, cr in rows:
        dr, cr = Decimal(str(dr)), Decimal(str(cr))
        if atype == AccountType.INCOME:
            income += cr - dr
        else:
            expenses += dr - cr
    return {
        "income": float(income),
        "expenses": float(expenses),
        "net": float(income - expenses),
    }


def pnl_month(db: Session) -> dict:
    """This month vs last, from posted lines. On a period calendar (#1504),
    this fiscal period vs the one before it and the same period of the
    prior fiscal year (period 7 against last year's period 7)."""
    today = date.today()
    cal = _calendar(db)
    if cal.is_weeks:
        return _pnl_period(db, cal, today)
    this_start, this_end = _month_bounds(today.year, today.month)
    prev_end = this_start - timedelta(days=1)
    prev_start, _ = _month_bounds(prev_end.year, prev_end.month)
    cur, prev = _pl_for(db, this_start, this_end), _pl_for(db, prev_start, prev_end)
    return {
        "this_month": {"label": this_start.strftime("%B %Y"), **cur},
        "last_month": {"label": prev_start.strftime("%B %Y"), **prev},
        "net_change": cur["net"] - prev["net"],
    }


def pnl_ytd(db: Session) -> dict:
    """Fiscal-year-to-date income, expenses and net, plus the cumulative net
    by month within the fiscal year (current month is month-to-date). Follows
    the first-month-of-fiscal-year setting (#444) and a period calendar's
    year (#1504); a January start is the calendar year and reads exactly as
    before."""
    from app.services.fiscal_year import fiscal_year_bounds, fiscal_year_label

    today = date.today()
    fy_start, fy_end = fiscal_year_bounds(db, today)
    totals = _pl_for(db, fy_start, today)

    cal = _calendar(db)
    if cal.is_weeks:
        return {
            "unit": "period",
            "year": fiscal_year_label(fy_start, fy_end),
            "income": totals["income"],
            "expenses": totals["expenses"],
            "net": totals["net"],
            "months": _ytd_by_period(db, cal, today),
        }

    months = []
    running = 0.0
    year, month = fy_start.year, fy_start.month
    while True:
        start, end = _month_bounds(year, month)
        if start > today:
            break
        # a period calendar's year starts on a day, not the 1st (#1504):
        # its first month counts from that day, so the months add up to
        # the card's total
        if start < fy_start:
            start = fy_start
        if end > today:
            end = today
        net = _pl_for(db, start, end)["net"]
        running += net
        months.append(
            {"month": start.strftime("%b"), "net": net, "cumulative": running}
        )
        if year == today.year and month == today.month:
            break
        month += 1
        if month == 13:
            month, year = 1, year + 1
    return {
        "year": fiscal_year_label(fy_start, fy_end),
        "income": totals["income"],
        "expenses": totals["expenses"],
        "net": totals["net"],
        "months": months,
    }


def _pnl_period(db: Session, cal, today: date) -> dict:
    from app.services import fiscal_calendar as fc

    def row(p) -> dict:
        return {**_period_point(p), **_pl_for(db, p.start, p.end)}

    cur = row(fc.period_of(cal, today))
    prev = row(fc.previous_period(cal, today))
    ago = row(fc.same_period_prior_year(cal, today))
    return {
        "unit": "period",
        "this_period": cur,
        "last_period": prev,
        "same_period_last_year": ago,
        "net_change": cur["net"] - prev["net"],
        "net_change_from_last_year": cur["net"] - ago["net"],
    }


def _ytd_by_period(db: Session, cal, today: date) -> list[dict]:
    """The profit card's trend on a period calendar: one point per fiscal
    period of the year so far, the current one to today, so the points add
    up to the card's year-to-date net."""
    from app.services import fiscal_calendar as fc

    out = []
    running = 0.0
    for p in fc.periods(cal, today):
        if p.start > today:
            break
        net = _pl_for(db, p.start, min(p.end, today))["net"]
        running += net
        out.append({**_period_point(p), "net": net, "cumulative": running})
    return out


def _totals_by_type_to(db: Session, date_end: date) -> dict:
    """Cumulative debit/credit totals per account type, from inception
    through date_end. One grouped query, at most six rows."""
    rows = (
        db.query(
            Account.account_type,
            func.coalesce(func.sum(TransactionLine.debit), 0),
            func.coalesce(func.sum(TransactionLine.credit), 0),
        )
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .join(Account, Account.id == TransactionLine.account_id)
        .filter(Transaction.date <= date_end)
        .group_by(Account.account_type)
        .all()
    )
    return {atype: (Decimal(str(dr)), Decimal(str(cr))) for atype, dr, cr in rows}


def balance_sheet_trend(db: Session) -> dict:
    """Assets, liabilities and equity at each of the last 12 month-ends.

    Mirrors /api/reports/balance-sheet semantics: balance-sheet accounts
    carry their natural-balance cumulative total, and current net income
    (income − cogs − expenses, which this app never closes into equity)
    folds into equity so the series actually balances.
    """
    today = date.today()
    cal = _calendar(db)
    if cal.is_weeks:
        # period ends instead of month ends (#1504), the current period to
        # today, as many as the company's year has
        points = [
            (_period_point(p), min(p.end, today)) for p in _last_periods(cal, today)
        ]
        return {
            "unit": "period",
            "months": [
                {**point, "as_of": e.isoformat(), **_balances_at(db, e)}
                for point, e in points
            ],
            "as_of": today.isoformat(),
        }
    ends = []
    year, month = today.year, today.month
    for _ in range(12):
        # the current month stops at today: the card says month-to-date, and a
        # post-dated entry later this month is not a balance anyone holds yet
        ends.append(min(_month_bounds(year, month)[1], today))
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    ends.reverse()  # oldest → newest; the last is the current month-to-date

    months = []
    for e in ends:
        months.append(
            {
                "month": e.strftime("%b"),
                "year": e.year,
                "as_of": e.isoformat(),
                **_balances_at(db, e),
            }
        )
    return {"months": months, "as_of": today.isoformat()}


def _balances_at(db: Session, e: date) -> dict:
    """Assets, liabilities and equity (current net income folded in) at the
    end of ``e``."""
    by_type = _totals_by_type_to(db, e)

    def _net(acct_type: AccountType, debit_normal: bool) -> Decimal:
        dr, cr = by_type.get(acct_type, (Decimal(0), Decimal(0)))
        return (dr - cr) if debit_normal else (cr - dr)

    assets = _net(AccountType.ASSET, True)
    liabilities = _net(AccountType.LIABILITY, False)
    equity_base = _net(AccountType.EQUITY, False)
    net_income = (
        _net(AccountType.INCOME, False)
        - _net(AccountType.COGS, True)
        - _net(AccountType.EXPENSE, True)
    )
    return {
        "assets": float(assets),
        "liabilities": float(liabilities),
        "equity": float(equity_base + net_income),
    }


def cash_position(db: Session) -> dict:
    """Cash on hand (active bank accounts) and a simple 30-day forecast:
    cash + receivables due within 30 days − payables due within 30 days.
    A forecast, not a promise — it assumes customers pay on the due date."""
    today = date.today()
    horizon = today + timedelta(days=30)
    cash = sum(r["balance"] for r in _bank_ledger_rows(db) if r["kind"] == "bank")
    ar_due = _f(
        db.query(func.coalesce(func.sum(Invoice.balance_due), 0))
        .filter(*_owing(), Invoice.due_date <= horizon)
        .scalar()
    )
    ap_due = _f(
        db.query(func.coalesce(func.sum(Bill.balance_due), 0))
        .filter(*_bills_owing(), Bill.due_date <= horizon)
        .scalar()
    )
    return {
        "cash": cash,
        "ar_due_30": ar_due,
        "ap_due_30": ap_due,
        "forecast_30": cash + ar_due - ap_due,
        "as_of": today.isoformat(),
    }


def open_pos(db: Session) -> dict:
    """Open purchase orders = committed but not yet billed."""
    open_status = (POStatus.SENT, POStatus.PARTIAL, POStatus.RECEIVED)
    rows = (
        db.query(PurchaseOrder)
        .filter(PurchaseOrder.status.in_(open_status))
        .order_by(PurchaseOrder.date.desc())
        .limit(5)
        .all()
    )
    total = _f(
        db.query(func.coalesce(func.sum(PurchaseOrder.total), 0))
        .filter(PurchaseOrder.status.in_(open_status))
        .scalar()
    )
    count = (
        db.query(func.count(PurchaseOrder.id))
        .filter(PurchaseOrder.status.in_(open_status))
        .scalar()
    )
    return {
        "count": int(count or 0),
        "total": total,
        "items": [
            {
                "id": po.id,
                "po_number": po.po_number,
                "vendor": po.vendor.name if po.vendor else "",
                "job": po.job.full_name if getattr(po, "job", None) else "",
                "status": po.status.value,
                "total": _f(po.total),
                "date": po.date.isoformat(),
            }
            for po in rows
        ],
    }


def receipts_review(db: Session) -> dict:
    """This company's scanned receipts not yet attached to a document (they
    expire after INTAKE_TTL_HOURS)."""
    from app.services import ocr_service

    try:
        entries = ocr_service.list_intake(db)
    except Exception:
        entries = []
    return {
        "count": len(entries),
        "items": [
            {
                "intake_id": e["intake_id"],
                "filename": e["original_filename"],
                "state": e["state"],
                "merchant": e.get("merchant"),
                "created_at": e["created_at"],
                "expires_in_hours": round(
                    ocr_service.INTAKE_TTL_HOURS - e["age_hours"], 1
                ),
            }
            for e in entries
        ],
        "ttl_hours": ocr_service.INTAKE_TTL_HOURS,
    }


def job_budget_vs_actual(db: Session) -> dict:
    """Active jobs ranked by how far over or under budget they project."""
    from app.services.job_costing import budget_vs_actual_all_jobs

    rows = budget_vs_actual_all_jobs(db)
    rows = [r for r in rows if r["revised"] or r["actual"] or r["committed"]]
    rows.sort(key=lambda r: (r["variance"] if r["revised"] else 0))
    return {
        "count": len(rows),
        "items": [
            {
                k: r[k]
                for k in (
                    "job_id",
                    "job_name",
                    "customer_name",
                    "status",
                    "revised",
                    "committed",
                    "actual",
                    "projected",
                    "variance",
                    "pct_used",
                )
            }
            for r in rows[:6]
        ],
        "totals": {
            k: sum(r[k] for r in rows)
            for k in ("revised", "committed", "actual", "projected", "variance")
        },
    }


# ── construction tiles ───────────────────────────────────────────────────
# A contractor's overview: what owners hold, what is held from subs, where
# billing stands against the work done, what is left to earn and what is
# committed to subs and suppliers. Each reads the report behind it as of
# today (one run per page load, shared by the tiles that use it).


def _cached(db: Session, key: str, build: Callable[[], dict]) -> dict:
    """One run of a report per request: the session lives as long as the
    request, so the tiles that read the same report share it."""
    cache = db.info.setdefault("_dashboard_reports", {})
    if key not in cache:
        cache[key] = build()
    return cache[key]


def _retainage(db: Session) -> dict:
    from app.services.retainage_report import retainage_report

    return _cached(db, "retainage", lambda: retainage_report(db, date.today()))


def _wip(db: Session) -> dict:
    from app.services.job_reports import wip_schedule

    return _cached(db, "wip", lambda: wip_schedule(db, date.today()))


def _commitments(db: Session) -> dict:
    from app.services.job_reports import commitment_status

    return _cached(db, "commitments", lambda: commitment_status(db, date.today()))


def _job_amounts(rows: list[dict], key: str) -> list[dict]:
    """The jobs behind a tile's total, largest first: what the tile shows on
    hover. A job at zero is left out."""
    out = [
        {"job_id": r["job_id"], "job": r["job_name"], "amount": _f(r[key])}
        for r in rows
        if r.get(key)
    ]
    out.sort(key=lambda r: -abs(r["amount"]))
    return out


def retainage_receivable(db: Session) -> dict:
    """Retainage owners hold from us: account 1150 as of today, by job."""
    data = _retainage(db)
    jobs = [
        {
            "job_id": j["job_id"],
            "job": j["job_name"],
            "amount": j["receivable"]["outstanding"],
        }
        for j in data["jobs"]
        if j["receivable"]["outstanding"]
    ]
    jobs.sort(key=lambda r: -abs(r["amount"]))
    return {"total": data["totals"]["receivable"], "jobs": jobs, "as_of": data["as_of"]}


def retainage_payable(db: Session) -> dict:
    """Retainage we hold from subs: account 2050 as of today, by job."""
    data = _retainage(db)
    jobs = [
        {
            "job_id": j["job_id"],
            "job": j["job_name"],
            "amount": j["payable"]["outstanding"],
        }
        for j in data["jobs"]
        if j["payable"]["outstanding"]
    ]
    jobs.sort(key=lambda r: -abs(r["amount"]))
    return {"total": data["totals"]["payable"], "jobs": jobs, "as_of": data["as_of"]}


def billing_position(db: Session) -> dict:
    """Over- and under-billing from the WIP schedule as of today: billed
    ahead of the work (a liability) and work done not yet billed (an asset)."""
    wip = _wip(db)
    over = _job_amounts(wip["rows"], "over_billing")
    under = _job_amounts(wip["rows"], "under_billing")
    return {
        "over": wip["totals"]["over_billing"],
        "under": wip["totals"]["under_billing"],
        "over_jobs": over,
        "under_jobs": under,
        "as_of": wip["as_of"],
    }


def backlog(db: Session) -> dict:
    """Revised contract less earned revenue on open jobs: the work still to
    earn, from the WIP schedule as of today."""
    wip = _wip(db)
    return {
        "total": wip["totals"]["backlog"],
        "jobs": _job_amounts(wip["rows"], "backlog"),
        "as_of": wip["as_of"],
    }


def committed_unbilled(db: Session) -> dict:
    """What open commitments (subcontracts and POs) still have to bill, on
    open jobs, from Commitment Status as of today."""
    data = _commitments(db)
    jobs = [
        {
            "job_id": j["job_id"],
            "job": j["job_name"],
            "amount": j["totals"]["remaining"],
        }
        for j in data["jobs"]
        if j["totals"]["remaining"]
    ]
    jobs.sort(key=lambda r: -abs(r["amount"]))
    return {"total": data["totals"]["remaining"], "jobs": jobs, "as_of": data["as_of"]}


def books_check(db: Session) -> dict:
    """Books Check as of today (#893): how many subledgers differ from their
    control accounts and the sentence the card says, with the report's
    address beside it."""
    from app.services.books_check import books_check as run

    data = run(db)
    return {
        "as_of": data["as_of"],
        "differences": data["differences"],
        "checked": data["checked"],
        "summary": data["summary"],
        "failing": [r["name"] for r in data["rows"] if r["status"] == "difference"],
    }


def ready_to_invoice(db: Session) -> dict:
    """Billing schedule milestones ready to invoice and not yet invoiced, on
    every job (#1090), the longest waiting first."""
    from app.services.billing_schedules import ready_to_invoice as ready

    return ready(db)


# ── registry ─────────────────────────────────────────────────────────────

# id → (title, size, description, builder). Size is a layout hint the page
# uses for the grid: "stat" = small number tile, "half" = half-width panel,
# "full" = full-width panel.
WIDGETS: dict[str, tuple[str, str, str, Callable[[Session], dict]]] = {
    "receivables": (
        "Total Receivables",
        "stat",
        "What customers owe (the A/R Aging total), with how many invoices are overdue",
        receivables,
    ),
    "overdue_invoices": (
        "Overdue Invoices",
        "half",
        "The oldest overdue invoices and who owes them",
        overdue_invoices,
    ),
    "active_customers": (
        "Active Customers",
        "stat",
        "How many customers are active",
        active_customers,
    ),
    "payables": (
        "Total Payables",
        "stat",
        "What is owed to vendors (the A/P Aging total), with how many bills are overdue",
        payables,
    ),
    "bank_balances": (
        "Bank Balances",
        "full",
        "Every active bank account and its balance",
        bank_balances,
    ),
    "ar_aging": ("A/R Aging", "half", "Receivables by age bucket", ar_aging),
    "monthly_revenue": (
        "Monthly Revenue",
        "half",
        "Billed revenue by month, last 12 months",
        monthly_revenue,
    ),
    "weekly_revenue": (
        "Weekly Revenue",
        "half",
        "This month's revenue by week, Sunday to Saturday",
        weekly_revenue,
    ),
    "recent_invoices": (
        "Recent Invoices",
        "half",
        "The last five invoices",
        recent_invoices,
    ),
    "recent_payments": (
        "Recent Payments",
        "half",
        "The last five payments received",
        recent_payments,
    ),
    "pnl_month": (
        "P&L: This Month vs Last",
        "half",
        "Income, expenses and net for this month beside last month",
        pnl_month,
    ),
    "pnl_ytd": (
        "P&L: Year to Date",
        "half",
        "Income, expenses and net for the year so far, with cumulative net by month",
        pnl_ytd,
    ),
    "balance_sheet_trend": (
        "Balance Sheet Trend",
        "full",
        "Assets, liabilities and equity at each month end, last 12 months",
        balance_sheet_trend,
    ),
    "cash_position": (
        "Cash Position",
        "half",
        "Cash on hand and a 30-day forecast from what's due",
        cash_position,
    ),
    "open_pos": (
        "Open Purchase Orders",
        "half",
        "Committed but not yet billed",
        open_pos,
    ),
    "receipts_review": (
        "Receipts to Review",
        "half",
        "Scanned receipts waiting to be turned into a bill or expense",
        receipts_review,
    ),
    "job_budget_vs_actual": (
        "Jobs: Budget vs Actual",
        "full",
        "Active jobs ranked by projected variance",
        job_budget_vs_actual,
    ),
    "retainage_receivable": (
        "Retainage Owed to Me",
        "stat",
        "Retainage owners hold from you (1150), by job",
        retainage_receivable,
    ),
    "retainage_payable": (
        "Retainage I Owe",
        "stat",
        "Retainage you hold from subs (2050), by job",
        retainage_payable,
    ),
    "billing_position": (
        "Over / Under Billed",
        "stat",
        "Billed ahead of the work, and work done not yet billed, from the WIP schedule",
        billing_position,
    ),
    "backlog": (
        "Backlog",
        "stat",
        "Revised contract less earned revenue on open jobs",
        backlog,
    ),
    "committed_unbilled": (
        "Committed, Not Yet Billed",
        "stat",
        "What open subcontracts and purchase orders still have to bill",
        committed_unbilled,
    ),
    "ready_to_invoice": (
        "Ready to Invoice",
        "half",
        "Billing schedule milestones ready to invoice on every job, with the "
        "day each became ready",
        ready_to_invoice,
    ),
    "books_check": (
        "Books Check",
        "half",
        "Whether every subledger agrees with its control account today",
        books_check,
    ),
}

# Cards only a construction company is offered.
CONSTRUCTION_ONLY = (
    "retainage_receivable",
    "retainage_payable",
    "billing_position",
    "backlog",
    "committed_unbilled",
)

# A contractor's receivables and payables leave retainage out (it sits on 1150
# and 2050, which the next tiles show), so the titles say so.
CONSTRUCTION_TITLES = {
    "Total Receivables": "Total Receivables (excl. retainage)",
    "Total Payables": "Total Payables (excl. retainage)",
}

# The order and set a company gets before anyone customises anything —
# the pre-2.8 overview, then the Books Check card (#893).
DEFAULT_LAYOUT = [
    "receivables",
    "overdue_invoices",
    "active_customers",
    "payables",
    "bank_balances",
    "monthly_revenue",
    "weekly_revenue",
    "ar_aging",
    "recent_invoices",
    "recent_payments",
    "books_check",
]


# What a nonprofit sees first: pledges and donors, no purchase orders,
# the grant (job) budget card on by default.
NONPROFIT_DEFAULT_LAYOUT = [
    "receivables",
    "overdue_invoices",
    "active_customers",
    "bank_balances",
    "monthly_revenue",
    "weekly_revenue",
    "recent_payments",
    "pnl_month",
    "cash_position",
    "job_budget_vs_actual",
    "books_check",
]


# What a contractor sees first: the money in and out, the retainage on both
# sides, where billing stands against the work, the backlog and what is
# committed to subs, then the classic overview.
CONSTRUCTION_DEFAULT_LAYOUT = [
    "receivables",
    "payables",
    "retainage_receivable",
    "retainage_payable",
    "billing_position",
    "backlog",
    "committed_unbilled",
    "overdue_invoices",
    "bank_balances",
    "monthly_revenue",
    "weekly_revenue",
    "ar_aging",
    "recent_invoices",
    "recent_payments",
    "books_check",
]


def default_layout(t=None) -> list[str]:
    if t is not None and t.is_nonprofit:
        return list(NONPROFIT_DEFAULT_LAYOUT)
    if t is not None and t.is_construction:
        return list(CONSTRUCTION_DEFAULT_LAYOUT)
    return list(DEFAULT_LAYOUT)


# Cards whose "invoice" is always an invoice: a billing schedule milestone
# is billed on an invoice, never a pledge, on a nonprofit too (its invoice
# prints as one, donor_documents.invoice_doc_kind), so the vocabulary swap
# keeps the invoice words and rewords the rest ("job" -> "grant"). The
# title, "Ready to Invoice", is no dictionary key and agrees as it is
# (NEW-289).
KEEPS_INVOICE_WORDS = {"ready_to_invoice"}


# On a period calendar (#1504) the cards that count by month say "period":
# id -> (title, description). Weekly Revenue keeps its calendar month.
PERIOD_WORDING = {
    "monthly_revenue": (
        "Revenue by Period",
        "Billed revenue by fiscal period, the last year of periods",
    ),
    "pnl_month": (
        "P&L: This Period vs Last",
        "Income, expenses and net for this period beside last period and "
        "the same period last year",
    ),
    "pnl_ytd": (
        "P&L: Year to Date",
        "Income, expenses and net for the fiscal year so far, with "
        "cumulative net by period",
    ),
    "balance_sheet_trend": (
        "Balance Sheet Trend",
        "Assets, liabilities and equity at each period end, the last year "
        "of periods",
    ),
}


def catalog(t=None, cal=None) -> list[dict]:
    """The card catalog in the company's words (t = Terms; None = business).
    ``cal`` is the company's fiscal calendar: on a period calendar the cards
    that count by month are worded by period (PERIOD_WORDING)."""
    weeks = cal is not None and cal.is_weeks
    if t is None:
        from app.services.terminology import Terms

        t = Terms()
    construction = t.is_construction

    def describe(wid, desc):
        if wid in KEEPS_INVOICE_WORDS:
            from app.services.terminology import keeping_invoice_words

            text = str.__str__(t.worded(keeping_invoice_words(desc)))
        else:
            text = t.text(desc)
        if wid == "receivables" and t.is_nonprofit:
            # the card counts pledges and program-fee invoices both (#952,
            # #969, #983); the vocabulary alone would call them all pledges
            text = text.replace(
                "how many pledges are overdue",
                "how many pledges and invoices are overdue",
            )
        return text

    return [
        {
            "id": wid,
            "title": t(
                CONSTRUCTION_TITLES.get(title, title) if construction else title
            ),
            "size": size,
            "description": describe(wid, desc),
        }
        for wid, (title, size, desc, _) in _worded(WIDGETS, weeks)
        if construction or wid not in CONSTRUCTION_ONLY
    ]


def _worded(widgets: dict, weeks: bool):
    """(id, (title, size, description, builder)) in order, the period
    wording swapped in on a period calendar."""
    for wid, (title, size, desc, build_fn) in widgets.items():
        if weeks and wid in PERIOD_WORDING:
            title, desc = PERIOD_WORDING[wid]
        yield wid, (title, size, desc, build_fn)


def build(db: Session, ids: list[str]) -> dict[str, dict]:
    """Data for the requested widgets. Unknown ids are skipped; a builder
    that raises reports its error in place of data so one broken card
    never takes the page down."""
    out: dict[str, dict] = {}
    for wid in ids:
        entry = WIDGETS.get(wid)
        if not entry:
            continue
        try:
            out[wid] = entry[3](db)
        except Exception as exc:  # pragma: no cover - defensive
            from app.services.safe_errors import safe_message

            out[wid] = {"error": safe_message(exc, f"dashboard widget {wid}")}
    return out
