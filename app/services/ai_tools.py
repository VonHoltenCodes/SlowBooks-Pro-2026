# ============================================================================
# SlowBooks Pro — AI Query Tools (Phase 9.5b — tool-calling LLM support)
#
# Sixteen read-only tools that an LLM can call to answer business questions:
#   "How much did I spend at Jack in the Box in 2025?"
#   "What are my unpaid invoices from ABC Corp?"
#   "What were my HSA payments in 2024?"
#
# Every tool:
#   1. Takes only serializable params (strings, ints, dates) — no objects
#   2. Returns plain dicts (no ORM models) with numeric → float conversion
#   3. Has a JSON schema (for tool-calling wire formats like OpenAI/Anthropic)
#   4. Applies strict read-only queries (no insert/update/delete possible)
#   5. Redacts any user secrets (API keys, etc.) from results
#
# Tools are registered in a TOOLS dict with their schema + callable. Each
# tool's schema follows the OpenAI function-calling format so it's portable
# across providers.
# ============================================================================

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.bills import Bill, BillLine, BillPayment, BillStatus
from app.models.contacts import Customer, Vendor
from app.models.invoices import INVOICE_NOT_POSTED, Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.transactions import Transaction
from app.services import imported_pay, labor_text


# Shared utility to convert Decimal → float for JSON serialization
def _to_float(val: Optional[Decimal]) -> Optional[float]:
    if val is None:
        return None
    return float(val)


# ============================================================================
# Tool implementations — each returns a dict (never ORM objects)
# ============================================================================


def search_bills(
    db: Session,
    vendor_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """Search for bills by vendor name and/or date range.

    Useful for: "Show me all bills from Acme Corp" or "Unpaid bills in March 2025"
    """
    q = db.query(Bill).join(Bill.vendor)

    if vendor_name:
        q = q.filter(Vendor.name.ilike(f"%{vendor_name}%"))

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Bill.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Bill.date <= ed)
        except (ValueError, TypeError):
            pass

    if status:
        q = q.filter(Bill.status == status)

    bills = q.order_by(Bill.date.desc()).limit(limit).all()

    return {
        "results": [
            {
                "id": b.id,
                "bill_number": b.bill_number,
                "vendor_name": b.vendor.name if b.vendor else None,
                "date": b.date.isoformat() if b.date else None,
                "total": _to_float(b.total),
                "balance_due": _to_float(b.balance_due),
                "status": b.status.value if b.status else None,
                # a bill on payment hold can't be paid until released (#1555)
                "on_hold": bool(b.on_hold),
                # SlowBooks Pro placed it from the paperwork (#1569): a
                # person signed in releases it, not the assistant
                "hold_placed_by_program": bool(
                    b.on_hold and b.hold_placed_by == "program"
                ),
            }
            for b in bills
        ],
        "count": len(bills),
    }


def search_invoices(
    db: Session,
    customer_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """Search for invoices by customer name and/or date range."""
    q = db.query(Invoice).join(Invoice.customer)

    if customer_name:
        q = q.filter(Customer.name.ilike(f"%{customer_name}%"))

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Invoice.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Invoice.date <= ed)
        except (ValueError, TypeError):
            pass

    if status:
        q = q.filter(Invoice.status == status)

    invoices = q.order_by(Invoice.date.desc()).limit(limit).all()

    return {
        "results": [
            {
                "id": i.id,
                "invoice_number": i.invoice_number,
                "customer_name": i.customer.name if i.customer else None,
                "date": i.date.isoformat() if i.date else None,
                "total": _to_float(i.total),
                "balance_due": _to_float(i.balance_due),
                "status": i.status.value if i.status else None,
            }
            for i in invoices
        ],
        "count": len(invoices),
    }


def search_transactions(
    db: Session,
    description: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """Search journal entries by description and/or date range.

    Useful for finding specific transactions, memos, or free-text searches.

    What this returns goes to the AI provider the company chose, which is a
    reader without payroll access whoever asked the question: a labor or
    time-off entry, or a paycheck imported from QuickBooks Desktop, is given
    without the employee's name, and is not found by the words of its
    description (the name is among them).
    """
    q = db.query(Transaction)

    if description:
        by_words = Transaction.description.ilike(f"%{description}%")
        for mark in labor_text.LABOR_MARKS:
            by_words = by_words & ~func.coalesce(Transaction.description, "").like(
                f"%{mark}%"
            )
        # ... nor an imported paycheck, named for its employee (#1934)
        by_words = by_words & ~imported_pay.is_pay_clause(Transaction)
        q = q.filter(
            or_(
                by_words,
                Transaction.reference.ilike(f"%{description}%"),
            )
        )

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Transaction.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Transaction.date <= ed)
        except (ValueError, TypeError):
            pass

    txns = q.order_by(Transaction.date.desc()).limit(limit).all()

    return {
        "results": [
            {
                "id": t.id,
                "date": t.date.isoformat() if t.date else None,
                "reference": t.reference,
                "description": imported_pay.without_name(t, t.description),
                "source_type": t.source_type,
            }
            for t in txns
        ],
        "count": len(txns),
    }


def list_vendors(
    db: Session,
    name_filter: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """List all vendors, optionally filtered by name."""
    q = db.query(Vendor)

    if name_filter:
        q = q.filter(Vendor.name.ilike(f"%{name_filter}%"))

    vendors = q.order_by(Vendor.name).limit(limit).all()
    from app.services.contact_balances import vendor_balances

    balances = vendor_balances(db, [v.id for v in vendors])

    return {
        "results": [
            {
                "id": v.id,
                "name": v.name,
                "company": v.company,
                "email": v.email,
                "phone": v.phone,
                "balance": _to_float(balances.get(v.id, 0)),
            }
            for v in vendors
        ],
        "count": len(vendors),
    }


def list_customers(
    db: Session,
    name_filter: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """List all customers, optionally filtered by name."""
    q = db.query(Customer)

    if name_filter:
        q = q.filter(Customer.name.ilike(f"%{name_filter}%"))

    customers = q.order_by(Customer.name).limit(limit).all()
    from app.services.contact_balances import customer_balances

    balances = customer_balances(db, [c.id for c in customers])

    return {
        "results": [
            {
                "id": c.id,
                "name": c.name,
                "company": c.company,
                "email": c.email,
                "phone": c.phone,
                "balance": _to_float(balances.get(c.id, 0)),
            }
            for c in customers
        ],
        "count": len(customers),
    }


def list_accounts(
    db: Session,
    account_type: Optional[str] = None,
    limit: int = 100,
) -> Dict[str, Any]:
    """List chart of accounts, optionally filtered by type (asset/liability/equity/income/expense/cogs)."""
    q = db.query(Account)

    if account_type:
        q = q.filter(Account.account_type == account_type)

    accounts = q.order_by(Account.account_number, Account.name).limit(limit).all()

    return {
        "results": [
            {
                "id": a.id,
                "account_number": a.account_number,
                "name": a.name,
                "account_type": a.account_type.value if a.account_type else None,
                "detail_type": a.detail_type,
                "detail_type_label": a.detail_type_label,
                "balance": _to_float(a.balance),
            }
            for a in accounts
        ],
        "count": len(accounts),
    }


def get_account_balance(
    db: Session,
    account_id: int,
) -> Dict[str, Any]:
    """Get the current balance of a specific account."""
    acct = db.query(Account).filter(Account.id == account_id).first()

    if not acct:
        return {"error": f"Account {account_id} not found", "balance": None}

    return {
        "account_id": acct.id,
        "account_number": acct.account_number,
        "name": acct.name,
        "account_type": acct.account_type.value if acct.account_type else None,
        "detail_type": acct.detail_type,
        "detail_type_label": acct.detail_type_label,
        "balance": _to_float(acct.balance),
    }


def _day(value: Optional[str], otherwise: date) -> date:
    return date.fromisoformat(value) if value else otherwise


def get_pl_summary(
    db: Session,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """The Profit & Loss report's own totals for a period: this fiscal year
    to date unless dates are given, on the company's default basis."""
    from app.routes.reports.financial import profit_loss
    from app.services.fiscal_year import fiscal_year_start

    try:
        end = _day(end_date, date.today())
        start = _day(start_date, fiscal_year_start(db, end))
    except ValueError:
        return {"error": "Dates are written YYYY-MM-DD."}
    report = profit_loss(start, end, db)
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "basis": report["basis"],
        "total_income": report["total_income"],
        "total_cogs": report["total_cogs"],
        "gross_profit": report["gross_profit"],
        "total_expense": report["total_expenses"],
        "net_income": report["net_income"],
    }


def get_balance_sheet(
    db: Session,
    as_of_date: Optional[str] = None,
) -> Dict[str, Any]:
    """The Balance Sheet report's own totals on a date: today unless one is
    given, on the company's default basis."""
    from app.routes.reports.financial import balance_sheet

    try:
        as_of = _day(as_of_date, date.today())
    except ValueError:
        return {"error": "Dates are written YYYY-MM-DD."}
    report = balance_sheet(as_of, db)
    assets, liabilities, equity = (
        report["total_assets"],
        report["total_liabilities"],
        report["total_equity"],
    )
    return {
        "as_of_date": as_of.isoformat(),
        "basis": report["basis"],
        "total_assets": assets,
        "total_liabilities": liabilities,
        "total_equity": equity,
        "accounting_equation_balanced": abs(assets - (liabilities + equity)) < 0.01,
    }


def get_tax_summary(
    db: Session,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Get tax-relevant summary: sales tax collected, expense totals by category."""
    # Sum of tax amounts on invoices in the period (sales tax collected); a
    # void invoice collected none
    q = db.query(Invoice).filter(Invoice.status.notin_(INVOICE_NOT_POSTED))
    sd = ed = None
    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Invoice.date >= sd)
        except (ValueError, TypeError):
            pass
    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Invoice.date <= ed)
        except (ValueError, TypeError):
            pass

    invoices = q.all()
    total_tax_collected = sum(Decimal(i.tax_amount or 0) for i in invoices)

    # Group expenses by account
    from app.services.account_label import account_label
    from app.services.settings_service import use_account_numbers

    numbered = use_account_numbers(db)
    expenses_by_account = {}
    # posted bills only: a void one was taken back and a draft posts nothing
    # yet (#1586)
    bill_lines = (
        db.query(BillLine)
        .join(BillLine.bill)
        .join(BillLine.account)
        .filter(Bill.status.notin_((BillStatus.VOID, BillStatus.DRAFT)))
    )
    # the bills of the same period as the invoices: the dates asked for were
    # read for the tax collected and not for the expenses
    if sd:
        bill_lines = bill_lines.filter(Bill.date >= sd)
    if ed:
        bill_lines = bill_lines.filter(Bill.date <= ed)
    for bl in bill_lines:
        if bl.account:
            key = account_label(
                bl.account.account_number, bl.account.name, numbered, " "
            )
            expenses_by_account[key] = _to_float(
                (Decimal(expenses_by_account.get(key, 0)) or 0)
                + (Decimal(bl.amount or 0) or 0)
            )

    return {
        "total_tax_collected": _to_float(total_tax_collected),
        "expenses_by_account": expenses_by_account,
    }


def get_sales_by_customer(
    db: Session,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Get total sales grouped by customer; a draft is not a sale yet."""
    q = db.query(Invoice).filter(Invoice.status != InvoiceStatus.DRAFT)

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Invoice.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Invoice.date <= ed)
        except (ValueError, TypeError):
            pass

    invoices = q.all()
    sales_by_customer = {}
    for inv in invoices:
        customer_name = inv.customer.name if inv.customer else "Unknown"
        sales_by_customer[customer_name] = _to_float(
            (Decimal(sales_by_customer.get(customer_name, 0)) or 0)
            + (Decimal(inv.total or 0) or 0)
        )

    return {
        "results": sorted(
            [{"customer": k, "total_sales": v} for k, v in sales_by_customer.items()],
            key=lambda x: x["total_sales"],
            reverse=True,
        ),
        "total": _to_float(sum(Decimal(v) for v in sales_by_customer.values())),
    }


def get_expenses_by_category(
    db: Session,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Get total expenses grouped by account/category — from the ledger
    (v2.22.3, #281): everything posted to expense and cost-of-goods
    accounts, bills when dated, expenses, register entries, card charges,
    payroll and journal entries, as the Profit & Loss counts them. It read
    bill lines alone, so a bank-fed, journal-entry company got an empty
    answer. The same query the Analytics page uses."""
    from app.services.analytics import AnalyticsEngine, account_label

    sd = ed = None
    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
        except (ValueError, TypeError):
            pass
    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
        except (ValueError, TypeError):
            pass

    from app.services.settings_service import use_account_numbers

    numbered = use_account_numbers(db)
    expenses_by_category = {}
    for number, name, amount in AnalyticsEngine(db).expenses_by_account(sd, ed):
        # as the page names it
        category_name = account_label(number, name, numbered)
        expenses_by_category[category_name] = _to_float(
            Decimal(str(expenses_by_category.get(category_name, 0)))
            + Decimal(str(amount))
        )

    return {
        "results": sorted(
            [
                {"category": k, "total_expenses": v}
                for k, v in expenses_by_category.items()
            ],
            key=lambda x: x["total_expenses"],
            reverse=True,
        ),
        "total": _to_float(sum(Decimal(v) for v in expenses_by_category.values())),
    }


def get_aging_report(
    db: Session,
) -> Dict[str, Any]:
    """Get A/R and A/P aging: outstanding balances by days past due, from the
    A/R and A/P Aging reports themselves (home currency, credits netted), so
    the assistant quotes the figures the reports and the ledger show. It
    used to age raw balances by document date, with no credits and no
    currency conversion (found integrating the 2.17.3 exploratory fixes)."""
    from app.routes.reports.payables_tax import ap_aging_report
    from app.routes.reports.receivables import ar_aging_report

    today = date.today()

    def buckets(totals):
        return {
            "current": totals["current"],
            "30": totals["over_30"],
            "60": totals["over_60"],
            "90": totals["over_90"],
        }

    ar = ar_aging_report(db, today)["totals"]
    ap = ap_aging_report(db, today)["totals"]
    return {
        "ar_aging": buckets(ar),
        "ap_aging": buckets(ap),
        "ar_unapplied_credits": ar.get("unapplied_credits", 0),
        "ap_unapplied_credits": ap.get("unapplied_credits", 0),
        "total_ar_outstanding": ar["total"],
        "total_ap_outstanding": ap["total"],
        "basis": "days past due; home currency; credits netted into current",
    }


def get_current_date(
    db: Session,
) -> Dict[str, Any]:
    """Get the current server date (useful for "as of today" queries)."""
    return {
        "current_date": date.today().isoformat(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def search_payments(
    db: Session,
    customer_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """Search for customer payments by customer name and/or date range."""
    q = db.query(Payment).join(Payment.customer)

    if customer_name:
        q = q.filter(Customer.name.ilike(f"%{customer_name}%"))

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(Payment.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(Payment.date <= ed)
        except (ValueError, TypeError):
            pass

    payments = q.order_by(Payment.date.desc()).limit(limit).all()

    return {
        "results": [
            {
                "id": p.id,
                "customer_name": p.customer.name if p.customer else None,
                "date": p.date.isoformat() if p.date else None,
                "amount": _to_float(p.amount),
                "method": p.method,
                "reference": p.reference,
            }
            for p in payments
        ],
        "count": len(payments),
    }


def search_bill_payments(
    db: Session,
    vendor_name: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """Search for vendor bill payments by vendor name and/or date range."""
    q = db.query(BillPayment).join(BillPayment.vendor)

    if vendor_name:
        q = q.filter(Vendor.name.ilike(f"%{vendor_name}%"))

    if start_date:
        try:
            sd = datetime.fromisoformat(start_date).date()
            q = q.filter(BillPayment.date >= sd)
        except (ValueError, TypeError):
            pass

    if end_date:
        try:
            ed = datetime.fromisoformat(end_date).date()
            q = q.filter(BillPayment.date <= ed)
        except (ValueError, TypeError):
            pass

    payments = q.order_by(BillPayment.date.desc()).limit(limit).all()

    return {
        "results": [
            {
                "id": p.id,
                "vendor_name": p.vendor.name if p.vendor else None,
                "date": p.date.isoformat() if p.date else None,
                "amount": _to_float(p.amount),
                "method": p.method,
                "check_number": p.check_number,
            }
            for p in payments
        ],
        "count": len(payments),
    }


# ============================================================================
# JSON schemas for tool-calling (OpenAI/Anthropic format)
# ============================================================================

TOOLS: Dict[str, Dict[str, Any]] = {
    "search_bills": {
        "name": "search_bills",
        "description": "Search for bills by vendor name, date range, or status",
        "parameters": {
            "type": "object",
            "properties": {
                "vendor_name": {
                    "type": "string",
                    "description": "Vendor name (partial match OK)",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
                "status": {
                    "type": "string",
                    "enum": ["draft", "unpaid", "partial", "paid", "void"],
                    "description": "Bill status",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 50)",
                },
            },
        },
        "func": search_bills,
    },
    "search_invoices": {
        "name": "search_invoices",
        "description": "Search for invoices by customer name, date range, or status",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Customer name (partial match OK)",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
                "status": {
                    "type": "string",
                    "enum": ["draft", "open", "sent", "partial", "paid", "void"],
                    "description": (
                        "Invoice status. open: posted, not marked sent. draft: "
                        "saved and not posted, so nothing is owed on it."
                    ),
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 50)",
                },
            },
        },
        "func": search_invoices,
    },
    "search_transactions": {
        "name": "search_transactions",
        "description": "Search journal entries by description, reference, or date",
        "parameters": {
            "type": "object",
            "properties": {
                "description": {
                    "type": "string",
                    "description": "Search memo, reference, or description",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 100)",
                },
            },
        },
        "func": search_transactions,
    },
    "list_vendors": {
        "name": "list_vendors",
        "description": "List all vendors, optionally filtered by name",
        "parameters": {
            "type": "object",
            "properties": {
                "name_filter": {
                    "type": "string",
                    "description": "Vendor name filter (partial match)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 100)",
                },
            },
        },
        "func": list_vendors,
    },
    "list_customers": {
        "name": "list_customers",
        "description": "List all customers, optionally filtered by name",
        "parameters": {
            "type": "object",
            "properties": {
                "name_filter": {
                    "type": "string",
                    "description": "Customer name filter (partial match)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 100)",
                },
            },
        },
        "func": list_customers,
    },
    "list_accounts": {
        "name": "list_accounts",
        "description": "List chart of accounts, optionally filtered by type",
        "parameters": {
            "type": "object",
            "properties": {
                "account_type": {
                    "type": "string",
                    "enum": [
                        "asset",
                        "liability",
                        "equity",
                        "income",
                        "expense",
                        "cogs",
                    ],
                    "description": "Account type",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 100)",
                },
            },
        },
        "func": list_accounts,
    },
    "get_account_balance": {
        "name": "get_account_balance",
        "description": "Get the current balance of a specific account",
        "parameters": {
            "type": "object",
            "properties": {
                "account_id": {
                    "type": "integer",
                    "description": "Account ID",
                },
            },
            "required": ["account_id"],
        },
        "func": get_account_balance,
    },
    "get_pl_summary": {
        "name": "get_pl_summary",
        "description": (
            "Get the Profit & Loss report's totals for a period (income, cost "
            "of goods sold, expenses, net income). Without dates: this fiscal "
            "year to date."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "First day of the period, YYYY-MM-DD",
                },
                "end_date": {
                    "type": "string",
                    "description": "Last day of the period, YYYY-MM-DD",
                },
            },
        },
        "func": get_pl_summary,
    },
    "get_balance_sheet": {
        "name": "get_balance_sheet",
        "description": (
            "Get the Balance Sheet report's totals (assets, liabilities, "
            "equity) as of a date, today when left out"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "as_of_date": {
                    "type": "string",
                    "description": "The day the balances are as of, YYYY-MM-DD",
                },
            },
        },
        "func": get_balance_sheet,
    },
    "get_tax_summary": {
        "name": "get_tax_summary",
        "description": "Get tax summary (sales tax collected, expenses by category)",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
            },
        },
        "func": get_tax_summary,
    },
    "get_sales_by_customer": {
        "name": "get_sales_by_customer",
        "description": "Get total sales (invoices) grouped by customer",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
            },
        },
        "func": get_sales_by_customer,
    },
    "get_expenses_by_category": {
        "name": "get_expenses_by_category",
        "description": "Get total expenses grouped by account/category",
        "parameters": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
            },
        },
        "func": get_expenses_by_category,
    },
    "get_aging_report": {
        "name": "get_aging_report",
        "description": "Get A/R and A/P aging report (outstanding balances by age)",
        "parameters": {
            "type": "object",
            "properties": {},
        },
        "func": get_aging_report,
    },
    "get_current_date": {
        "name": "get_current_date",
        "description": "Get the current server date and timestamp",
        "parameters": {
            "type": "object",
            "properties": {},
        },
        "func": get_current_date,
    },
    "search_payments": {
        "name": "search_payments",
        "description": "Search for customer payments by customer name and/or date",
        "parameters": {
            "type": "object",
            "properties": {
                "customer_name": {
                    "type": "string",
                    "description": "Customer name (partial match OK)",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 50)",
                },
            },
        },
        "func": search_payments,
    },
    "search_bill_payments": {
        "name": "search_bill_payments",
        "description": "Search for vendor bill payments by vendor name and/or date",
        "parameters": {
            "type": "object",
            "properties": {
                "vendor_name": {
                    "type": "string",
                    "description": "Vendor name (partial match OK)",
                },
                "start_date": {
                    "type": "string",
                    "description": "Start date (YYYY-MM-DD)",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date (YYYY-MM-DD)",
                },
                "limit": {
                    "type": "integer",
                    "description": "Max results (default 50)",
                },
            },
        },
        "func": search_bill_payments,
    },
}


def get_tool_schema(tool_name: str) -> Optional[Dict[str, Any]]:
    """Return the JSON schema for a tool (without the func)."""
    if tool_name not in TOOLS:
        return None
    spec = TOOLS[tool_name]
    return {
        "name": spec["name"],
        "description": spec["description"],
        "parameters": spec["parameters"],
    }


def call_tool(tool_name: str, db: Session, **params) -> Dict[str, Any]:
    """Call a tool by name with the given parameters.

    On exception, returns only the exception class name (not str(e)) so
    we don't leak SQL fragments, stack-trace excerpts, or other internal
    detail into the response that flows back through the AI layer to the
    user. The exception itself is still raised in the logs by SQLAlchemy
    / Python's default handler.
    """
    if tool_name not in TOOLS:
        return {"error": f"Unknown tool: {tool_name}"}
    try:
        return TOOLS[tool_name]["func"](db, **params)
    except Exception as e:
        return {"error": f"{tool_name} failed: {type(e).__name__}"}
