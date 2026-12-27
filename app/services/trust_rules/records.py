"""The printed records a state's rule asks for, in the shape
app/services/brokerage_reports.py describes. A state's module lists the ones
it uses, and cites the subsection each is from; the columns here are what
Illinois 1450.750(i) names."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.brokerage import BrokerageDeal, TrustAccount, TrustEntry
from app.services import brokerage as calc
from app.services import trust
from app.services.accounting import _q
from app.services.bank_check_details import describe, for_check
from app.services.bank_register import date_text
from app.services.brokerage import ZERO, dec
from app.services.brokerage_reports import (
    _day,
    _span,
    _sum,
    _trust_account,
    col,
    section,
    three_way,
)


@dataclass(frozen=True)
class Ask:
    account_id: Optional[int] = None
    start: Optional[date] = None
    end: Optional[date] = None
    as_of: Optional[date] = None
    # print whole account numbers: on paper only, never on the screen
    full_numbers: bool = False
    # the days the state's rule counts as business days, and the day it is
    context: object = None


def _money_columns(name: str, about: str = "For") -> list[dict]:
    return [
        col("date", "Date", "date"),
        col("name", name),
        col("about", about),
        col("reference", "Check number or reference"),
        col("received", "Received", "money"),
        col("paid", "Paid out", "money"),
        col("running", "Balance", "money"),
    ]


def _name(e: TrustEntry) -> str:
    """Whose money came in, naming who handed it over when that was someone
    else; or who was paid."""
    if e.kind == "receipt":
        if e.on_behalf_of:
            return f"{e.on_behalf_of} (from {e.party})"
        return e.party
    if e.kind == "commission":
        return f"The brokerage, into {e.to_account.name}"
    return e.party


def _row(e, came_in: bool, name: str, about: str, running: Decimal, link: str) -> dict:
    amount = _q(e.amount)
    return {
        "link": link,
        "date": e.date.isoformat(),
        "name": name,
        "about": f"{about} (void)" if e.voided else about,
        "reference": e.reference or "",
        "received": amount if came_in and not e.voided else None,
        "paid": amount if not came_in and not e.voided else None,
        "running": running,
        "style": "void" if e.voided else "",
    }


def _own_about(e, purpose: str) -> str:
    words = trust.own_words(e)
    return words if e.kind == "fee" else f"{words}{purpose}"


def journal(db: Session, ask: Ask) -> dict:
    """Every receipt and payment of one account in the order it happened, a
    day's receipts before its payments, with the balance after each."""
    account = _trust_account(db, ask.account_id)
    bank = describe(db, account.id)["bank_name"] or "The bank"
    lines = [
        (e.date, e.kind != "receipt", 0, e.id, e, e.deal)
        for e in db.query(TrustEntry).filter_by(account_id=account.id)
    ] + [
        (e.date, e.kind != "in", 1, e.id, e, None)
        for e in trust.own_entries(db, account.id)
    ]
    running, opening, rows = ZERO, ZERO, []
    for on, goes_out, _own, _id, e, deal in sorted(lines, key=lambda x: x[:4]):
        if on > ask.end:
            break
        if not e.voided:
            running += -dec(e.amount) if goes_out else dec(e.amount)
        if on < ask.start:
            opening = running
            continue
        if deal is not None:
            name, about = _name(e), deal.property_address
        else:
            name = bank if e.kind == "fee" else "The brokerage"
            about = _own_about(e, " for service charges")
        rows.append(
            _row(
                e,
                not goes_out,
                name,
                about,
                _q(running),
                f"/#/journal/{e.transaction_id}",
            )
        )
    first = {
        "date": ask.start.isoformat(),
        "name": "Balance brought forward",
        "running": _q(opening),
        "style": "subtotal",
    }
    notes = []
    books = trust.book_balance(db, account, ask.end)
    if books != _q(running):
        notes.append(
            f"The books have {calc.usd(books)} in this account on "
            f"{date_text(ask.end)}, not the {calc.usd(running)} here. The Three-Way "
            "Reconciliation lists the difference."
        )
    return {
        "title": f"Escrow Journal: {account.name}",
        "account_id": account.id,
        **_span(ask.start, ask.end),
        "notes": notes,
        "sections": [
            section(
                account.name,
                _money_columns("Received for or paid to"),
                [first, *rows],
                {
                    "date": "Total",
                    **_sum(rows, "received", "paid"),
                    "running": _q(running),
                },
            )
        ],
    }


GROUPS = {"sale": "Sales", "lease": "Leases"}


def _parties(deal: BrokerageDeal) -> str:
    lease = deal.deal_type == "lease"
    return (
        f"{'Landlord' if lease else 'Seller'}: {deal.seller_names or 'not entered'}. "
        f"{'Tenant' if lease else 'Buyer'}: {deal.buyer_names or 'not entered'}."
    )


def ledgers(db: Session, ask: Ask) -> dict:
    """A ledger for each deal with an entry in the period or a balance at the
    end of it: sales, then leases, then the brokerage's own funds."""
    account = _trust_account(db, ask.account_id)
    columns = _money_columns("Received from or paid to", "What")
    by_deal: dict[int, list[TrustEntry]] = defaultdict(list)
    for e in db.query(TrustEntry).filter(
        TrustEntry.account_id == account.id, TrustEntry.date <= ask.end
    ):
        by_deal[e.deal_id].append(e)
    deals = db.query(BrokerageDeal).filter(BrokerageDeal.id.in_(by_deal))
    sections = []

    def add(title, group, rows, notes, balance) -> None:
        total = {"date": "Total", **_sum(rows, "received", "paid"), "running": balance}
        sections.append(
            {**section(title, columns, rows, total), "group": group, "notes": notes}
        )

    order = {"sale": 0, "lease": 1}
    for deal in sorted(
        deals, key=lambda d: (order[d.deal_type], d.property_address, d.id)
    ):
        balance = trust.balance(deal, account.id, ask.end)
        if not balance and all(e.date < ask.start for e in by_deal[deal.id]):
            continue
        lease = deal.deal_type == "lease"
        rows = [
            _row(
                r.entry,
                r.entry.kind == "receipt",
                _name(r.entry),
                trust.kind_words(r.entry.kind, lease),
                r.running,
                f"/#/journal/{r.entry.transaction_id}",
            )
            for r in trust.ledger(deal, account.id)[account.id]
            if r.entry.date <= ask.end
        ]
        add(
            deal.property_address,
            GROUPS[deal.deal_type],
            rows,
            [_parties(deal)],
            balance,
        )
    own = [r for r in trust.own_ledger(db, account.id) if r.entry.date <= ask.end]
    if own:
        rows = [
            _row(
                r.entry,
                r.entry.kind == "in",
                "The bank" if r.entry.kind == "fee" else "The brokerage",
                trust.own_words(r.entry),
                r.running,
                f"/#/journal/{r.entry.transaction_id}",
            )
            for r in own
        ]
        add(
            "The brokerage's own funds, for service charges",
            "The brokerage's own funds",
            rows,
            [],
            trust.own_balance(db, account.id, ask.end),
        )
    return {
        "title": f"Escrow Ledgers: {account.name}",
        "account_id": account.id,
        **_span(ask.start, ask.end),
        "sections": sections
        or [
            section(
                account.name,
                columns,
                [],
                None,
                "No deal had money in this account in this period.",
            )
        ],
    }


def reconciliation(db: Session, ask: Ask, months: Callable) -> dict:
    """The written work sheet: the bank statement, the journal and the
    ledgers on the statement's day, and the dates the reconciliation is
    judged by."""
    base = three_way(db, ask.account_id, ask.as_of)
    account = db.get(Account, base["account_id"])
    bank, book = base["statement_balance"], base["book_balance"]
    held = _q(base["ledger_total"] + base["own_funds"])
    parts = {s["title"]: s for s in base["sections"]}
    out = parts.get("From the bank statement to the books")
    figures = [{"label": "Balance on the bank statement", "amount": bank}]
    adjusted = None
    if out is not None:
        money = _sum(out["rows"], "amount")["amount"]
        adjusted = _q(bank + money)
        figures += [
            {"label": "In the books and not on the statement", "amount": money},
            {
                "label": "Bank balance with those counted",
                "amount": adjusted,
                "style": "subtotal",
            },
        ]
    figures += [
        {"label": "Balance of the journal", "amount": book, "style": "subtotal"},
        {"label": "Total of the deals' ledgers", "amount": base["ledger_total"]},
        {"label": "The brokerage's own funds", "amount": base["own_funds"]},
        {"label": "Balance of the ledgers", "amount": held, "style": "subtotal"},
    ]
    agree = adjusted is not None and adjusted == book == held
    row = db.query(TrustAccount).filter_by(account_id=account.id).one()
    ends = base["statement_date"]
    month = next(
        (
            m
            for m in months(db, row, ask.context)
            if ends and f"{m['month']:%Y-%m}" == ends[:7]
        ),
        {},
    )
    dates = [
        {"label": label, "date": month[key].isoformat() if month.get(key) else None}
        for label, key in (
            ("Last day of the month covered", "month"),
            ("Statement received", "received_date"),
            ("Reconciliation due", "due"),
            ("Reconciled", "reconciled_date"),
            ("Keep until", "keep_until"),
        )
    ]
    sections = [
        section(
            "The balances compared",
            [col("label", "The balances compared"), col("amount", "Amount", "money")],
            figures,
        )
    ]
    if out is not None:
        sections.append({**out, "title": "In the books and not on the statement"})
        sections[-1]["total"] = {"date": "Total", **_sum(out["rows"], "amount")}
        sections[-1]["empty"] = "Everything in the books is on the statement."
        sections.append(
            section("Dates", [col("label", "Dates"), col("date", "Day", "date")], dates)
        )
    if parts["From the deals' ledgers to the books"]["rows"]:
        sections.append(parts["From the deals' ledgers to the books"])
    sections.append(parts["The deals' ledgers"])
    if bank is None:
        notes = base["notes"]
    elif agree:
        notes = ["The bank statement, the journal and the ledgers agree."]
    else:
        notes = ["The bank statement, the journal and the ledgers do not agree."]
    return {
        **base,
        "title": f"Monthly Reconciliation Statement: {account.name}",
        "agree": agree,
        "notes": notes,
        "sections": sections,
    }


def account_log(db: Session, ask: Ask) -> dict:
    """Every escrow account's number and its bank's name and address, the
    ones opened for one deal among them."""
    rows = []
    for row in (
        db.query(TrustAccount)
        .join(Account, TrustAccount.account_id == Account.id)
        .order_by(Account.name)
    ):
        bank = describe(db, row.account_id)
        number = (
            f"Ends in {bank['account_number_last_four']}"
            if bank["has_account_number"]
            else "Not entered"
        )
        if ask.full_numbers and bank["has_account_number"]:
            number = for_check(db, row.account_id)["account_number"] or number
        deal = db.get(BrokerageDeal, row.deal_id) if row.deal_id else None
        rows.append(
            {
                "link": f"/#/brokerage/trust/{row.id}",
                "account": row.account.name,
                "number": number,
                "bank": bank["bank_name"] or "Not entered",
                "address": row.bank_address or "Not entered",
                "deal": deal.property_address if deal else "",
                "status": "Open" if row.account.is_active else "Inactive",
            }
        )
    return {
        "title": "Master Escrow Account Log",
        **_day(date.today()),
        "sections": [
            section(
                "Escrow accounts",
                [
                    col("account", "Account"),
                    col("number", "Account number"),
                    col("bank", "Bank"),
                    col("address", "Bank's address"),
                    col("deal", "Opened for one deal"),
                    col("status", "Status"),
                ],
                rows,
                None,
                "No bank account is marked as a trust account yet.",
            )
        ],
    }
