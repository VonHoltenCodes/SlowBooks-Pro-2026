"""The Brokerage reports (#1696): agent production, pending closings,
commission by lead source or office, an agent's statement, earnest money by
holder, the deals' trust balances and ledgers, and the three-way
reconciliation of a trust account.

Each is a dict of one shape, so the screen, the printed page and the CSV draw
the same figures: a title, the period in words, and sections of columns, rows
and a total. Nothing here posts, and every commission figure is read from the
statement a closing kept, so a plan changed since changes no report.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.banking import Reconciliation, ReconciliationStatus
from app.models.bills import BillPayment, BillStatus
from app.models.brokerage import (
    BrokerageAgent,
    BrokerageDeal,
    DealBill,
    EarnestHeld,
    TrustAccount,
    TrustEntry,
)
from app.models.contacts import Vendor
from app.models.invoices import InvoiceStatus
from app.models.transactions import Transaction, TransactionLine
from app.services import brokerage as calc
from app.services import trust
from app.services.accounting import _q
from app.services.bank_register import date_text, source_link, source_word
from app.services.brokerage import ZERO, dec
from app.services.reconciliation import report as reconciliation_report
from app.services.voids import voided_transaction_ids

HOLDER_WORDS = {
    "title_company": "Title company",
    "closing_company": "Closing company",
    "attorney": "Attorney",
    "other_brokerage": "Other brokerage",
    "other": "Someone else",
}


def col(key: str, label: str, kind: str = "text") -> dict:
    return {"key": key, "label": label, "kind": kind}


def section(title: str, columns: list, rows: list, total=None, empty="") -> dict:
    return {
        "title": title,
        "columns": columns,
        "rows": rows,
        "total": total,
        "empty": empty,
    }


def _span(start: date, end: date) -> dict:
    return {
        "period": f"{date_text(start)} to {date_text(end)}",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    }


def _day(on: date) -> dict:
    return {"period": f"As of {date_text(on)}", "as_of": on.isoformat()}


def _sum(rows: list, *keys: str) -> dict:
    return {k: _q(sum((dec(r.get(k)) for r in rows), ZERO)) for k in keys}


def _deal_link(deal: BrokerageDeal) -> str:
    return f"/#/brokerage/deals/{deal.id}"


def _sides(deal: BrokerageDeal) -> int:
    return 2 if deal.side == "both" else 1


def _closed(db: Session, start: date, end: date) -> list[BrokerageDeal]:
    return (
        db.query(BrokerageDeal)
        .filter(
            BrokerageDeal.status == "closed",
            BrokerageDeal.closed_date >= start,
            BrokerageDeal.closed_date <= end,
        )
        .order_by(BrokerageDeal.closed_date, BrokerageDeal.close_seq)
        .all()
    )


# ---------------------------------------------------------------------------
# Agent production
# ---------------------------------------------------------------------------


def production(db: Session, start: date, end: date) -> dict:
    """What each agent closed in the period. A deal's sides and volume are
    shared by the agents' parts of it, so the total is the company's own."""
    figures: dict[int, dict] = defaultdict(lambda: defaultdict(lambda: ZERO))
    by_vendor = {a.vendor_id: a for a in db.query(BrokerageAgent)}
    for deal in _closed(db, start, end):
        s = json.loads(deal.statement)
        sides = Decimal(_sides(deal))
        volume = _q(deal.price) * sides
        left = volume
        for n, a in enumerate(s["agents"]):
            f = figures[a["agent_id"]]
            part = dec(a["share_percent"]) / 100
            # the last agent takes the odd cent
            mine = left if n == len(s["agents"]) - 1 else _q(volume * part)
            left -= mine
            f["sides"] += sides * part
            f["volume"] += mine
            f["company_share"] += dec(a["company_share"])
            f["earned"] += dec(a["charges_total"])
        # an agent's own net, and a team split paid to the team's lead
        for p in s["payables"]:
            if p["account"] == "agent" and p["vendor_id"] in by_vendor:
                figures[by_vendor[p["vendor_id"]].id]["earned"] += dec(p["amount"])
    rows = []
    for agent in (
        db.query(BrokerageAgent)
        .join(Vendor, BrokerageAgent.vendor_id == Vendor.id)
        .order_by(Vendor.name)
    ):
        if agent.id not in figures and not agent.is_active:
            continue
        f = figures[agent.id]
        ytd = calc.year_to_date(db, agent, end)
        cap = agent.plan.cap_amount if agent.plan else None
        rows.append(
            {
                "agent_id": agent.id,
                "agent": agent.name,
                "office": agent.office or "",
                "sides": f["sides"],
                "volume": _q(f["volume"]),
                "earned": _q(f["earned"]),
                "company_share": _q(f["company_share"]),
                "year_start": ytd.start.isoformat(),
                "cap": cap,
                "toward_cap": None if cap is None else ytd.company_share,
                "left": (
                    None if cap is None else max(ZERO, _q(cap - ytd.company_share))
                ),
            }
        )
    total = _sum(rows, "volume", "earned", "company_share")
    total["sides"] = sum((r["sides"] for r in rows), ZERO)
    return {
        "title": "Agent Production",
        **_span(start, end),
        "sections": [
            section(
                "Agents",
                [
                    col("agent", "Agent"),
                    col("office", "Office"),
                    col("sides", "Sides", "num"),
                    col("volume", "Volume", "money"),
                    col("earned", "Commission earned", "money"),
                    col("company_share", "Company's share", "money"),
                    col("year_start", "Plan year from", "date"),
                    col("cap", "Cap", "money"),
                    col("toward_cap", "Toward the cap", "money"),
                    col("left", "Left to the cap", "money"),
                ],
                rows,
                {"agent": "Total", **total},
                "No agents yet.",
            )
        ],
    }


# ---------------------------------------------------------------------------
# Pending closings, and commission by lead source or office
# ---------------------------------------------------------------------------


def pending(db: Session) -> dict:
    deals = db.query(BrokerageDeal).filter_by(status="pending").all()
    today = date.today()
    rows = []
    for d in sorted(deals, key=lambda d: (d.expected_closing_date or date.max, d.id)):
        try:
            s = calc.statement(db, d, d.expected_closing_date or today)
            share, note = dec(s["company_share"]), ""
        except calc.BrokerageProblem as exc:
            share, note = None, str(exc)
        rows.append(
            {
                "link": _deal_link(d),
                "property": d.property_address,
                "client": d.job.customer.name,
                "side": calc.side_words(d),
                "agents": ", ".join(a.agent.name for a in d.agents),
                "closing": (
                    d.expected_closing_date.isoformat()
                    if d.expected_closing_date
                    else None
                ),
                "price": _q(d.price),
                "commission": calc.gross_commission(d),
                "company_share": share,
                "note": note,
            }
        )
    return {
        "title": "Pending Closings",
        **_day(today),
        "sections": [
            section(
                "Pending deals",
                [
                    col("property", "Property"),
                    col("client", "Client"),
                    col("side", "Side"),
                    col("agents", "Agents"),
                    col("closing", "Expected closing", "date"),
                    col("price", "Price", "money"),
                    col("commission", "Commission expected", "money"),
                    col("company_share", "Company's share", "money"),
                ],
                rows,
                {
                    "property": "Total",
                    **_sum(rows, "price", "commission", "company_share"),
                },
                "No deals are pending.",
            )
        ],
        "notes": [f"{r['property']}: {r['note']}" for r in rows if r["note"]],
    }


def by_source(db: Session, start: date, end: date, by: str = "lead_source") -> dict:
    """Closed deals grouped by lead source or by office, however it was typed
    ("Sign" and "sign" are one), the most commission first."""
    word = "Office" if by == "office" else "Lead source"
    groups: dict[str, dict] = {}
    for d in _closed(db, start, end):
        name = (getattr(d, by) or "").strip()
        g = groups.setdefault(
            name.casefold(),
            {
                "name": name or "Not set",
                "deals": 0,
                "sides": 0,
                "volume": ZERO,
                "commission": ZERO,
                "company_share": ZERO,
            },
        )
        s = json.loads(d.statement)
        g["deals"] += 1
        g["sides"] += _sides(d)
        g["volume"] += _q(d.price) * _sides(d)
        g["commission"] += dec(s["gross"])
        g["company_share"] += dec(s["company_share"])
    rows = sorted(groups.values(), key=lambda g: (-g["commission"], g["name"]))
    return {
        "title": f"Commission by {word.title()}",
        "by": by,
        **_span(start, end),
        "sections": [
            section(
                "Closed deals",
                [
                    col("name", word),
                    col("deals", "Deals", "int"),
                    col("sides", "Sides", "int"),
                    col("volume", "Volume", "money"),
                    col("commission", "Commission", "money"),
                    col("company_share", "Company's share", "money"),
                ],
                rows,
                {
                    "name": "Total",
                    "deals": sum(r["deals"] for r in rows),
                    "sides": sum(r["sides"] for r in rows),
                    **_sum(rows, "volume", "commission", "company_share"),
                },
                "No deals closed in this period.",
            )
        ],
    }


# ---------------------------------------------------------------------------
# An agent's statement
# ---------------------------------------------------------------------------


def _charge_owed(charge, on: date) -> Decimal:
    """What of a charge was still owed at the end of a day."""
    if charge.date > on:
        return ZERO
    owed = dec(charge.amount)
    owed -= sum((dec(t.amount) for t in charge.taken if t.deal.closed_date <= on), ZERO)
    invoice = charge.invoice
    if invoice and invoice.status != InvoiceStatus.VOID and invoice.date <= on:
        owed -= dec(charge.billed_amount)
    return _q(owed)


def agent_statement(db: Session, agent_id: int, start: date, end: date) -> dict:
    agent = db.get(BrokerageAgent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    commissions, payments = [], []
    for d in _closed(db, start, end):
        s = json.loads(d.statement)
        own = next((a for a in s["agents"] if a["agent_id"] == agent.id), None)
        paid = [
            p
            for p in s["payables"]
            if p["account"] == "agent" and p["vendor_id"] == agent.vendor_id
        ]
        if own is None and not paid:
            continue
        charges = dec(own["charges_total"]) if own else ZERO
        net = _q(sum((dec(p["amount"]) for p in paid), ZERO))
        direct = _q(sum((dec(p["amount"]) for p in paid if p["paid_at_closing"]), ZERO))
        commissions.append(
            {
                "link": _deal_link(d),
                "date": d.closed_date.isoformat(),
                "property": d.property_address,
                "commission": _q(net + charges),
                "charges": charges,
                "net": net,
            }
        )
        if direct:
            payments.append(
                {
                    "date": d.closed_date.isoformat(),
                    "what": f"{d.property_address}, paid at the closing",
                    "reference": d.closing_company or "",
                    "amount": direct,
                }
            )
    bills = [
        link
        for link in db.query(DealBill)
        if link.bill.vendor_id == agent.vendor_id
        and link.bill.status != BillStatus.VOID
    ]
    where = {link.bill_id: link.deal.property_address for link in bills}
    paid_so_far = ZERO
    for payment in (
        db.query(BillPayment)
        .filter_by(vendor_id=agent.vendor_id, is_voided=False)
        .filter(BillPayment.date <= end)
        .order_by(BillPayment.date, BillPayment.id)
    ):
        for a in payment.allocations:
            if a.bill_id not in where:
                continue
            paid_so_far += dec(a.amount)
            if payment.date >= start:
                payments.append(
                    {
                        "link": f"/#/bill-payments/{payment.id}",
                        "date": payment.date.isoformat(),
                        "what": f"{where[a.bill_id]}, bill {a.bill.bill_number}",
                        "reference": payment.check_number or "",
                        "amount": _q(a.amount),
                    }
                )
    payments.sort(key=lambda p: p["date"])
    billed = sum((dec(b.bill.total) for b in bills if b.bill.date <= end), ZERO)
    charge_rows = [
        {
            "date": c.date.isoformat(),
            "description": c.description,
            "amount": _q(c.amount),
            "owed": _charge_owed(c, end),
        }
        for c in sorted(agent.charges, key=lambda c: (c.date, c.id))
        if start <= c.date <= end
    ]
    earned = _sum(commissions, "commission", "charges", "net")
    total_paid = _sum(payments, "amount")["amount"]
    summary = [
        ("Commission earned", earned["commission"]),
        ("Less charges taken out of it", -earned["charges"]),
        ("Commission to be paid", earned["net"]),
        ("Paid in this period", total_paid),
        (
            f"Commission still owed to the agent on {date_text(end)}",
            _q(billed - paid_so_far),
        ),
        (
            f"Charges the agent still owes on {date_text(end)}",
            _q(sum((_charge_owed(c, end) for c in agent.charges), ZERO)),
        ),
    ]
    return {
        "title": f"Agent Statement: {agent.name}",
        "agent_id": agent.id,
        **_span(start, end),
        "sections": [
            section(
                "Summary",
                [col("label", "Summary"), col("amount", "Amount", "money")],
                [{"label": label, "amount": amount} for label, amount in summary],
            ),
            section(
                "Commissions",
                [
                    col("date", "Closed", "date"),
                    col("property", "Property"),
                    col("commission", "Commission", "money"),
                    col("charges", "Charges taken", "money"),
                    col("net", "To be paid", "money"),
                ],
                commissions,
                {"date": "Total", **earned},
                "No deals closed in this period.",
            ),
            section(
                "Charges",
                [
                    col("date", "Date", "date"),
                    col("description", "Charge"),
                    col("amount", "Amount", "money"),
                    col("owed", "Still owed", "money"),
                ],
                charge_rows,
                {"date": "Total", **_sum(charge_rows, "amount", "owed")},
                "No charges in this period.",
            ),
            section(
                "Payments",
                [
                    col("date", "Date", "date"),
                    col("what", "For"),
                    col("reference", "Check or paid by"),
                    col("amount", "Amount", "money"),
                ],
                payments,
                {"date": "Total", "amount": total_paid},
                "No payments in this period.",
            ),
        ],
    }


# ---------------------------------------------------------------------------
# Earnest money, whoever holds it
# ---------------------------------------------------------------------------


def _trust_deals(db: Session, as_of: date, account_id: Optional[int] = None) -> list:
    """(deal, trust account, received, paid out, last entry) by the day."""
    q = db.query(TrustEntry).filter(
        TrustEntry.voided.is_(False), TrustEntry.date <= as_of
    )
    if account_id is not None:
        q = q.filter(TrustEntry.account_id == account_id)
    groups: dict[tuple, list] = defaultdict(list)
    for e in q:
        groups[(e.deal_id, e.account_id)].append(e)
    out = []
    for entries in groups.values():
        received = sum((dec(e.amount) for e in entries if e.kind == "receipt"), ZERO)
        paid = sum((dec(e.amount) for e in entries if e.kind != "receipt"), ZERO)
        first = entries[0]
        out.append(
            (
                first.deal,
                first.account,
                _q(received),
                _q(paid),
                max(e.date for e in entries),
            )
        )
    return sorted(out, key=lambda r: (r[1].name, r[0].property_address, r[0].id))


def earnest_money(db: Session, as_of: date) -> dict:
    """Everything held on a day, holder by holder: this brokerage's trust
    accounts from its deals' ledgers, everyone else from what deals record."""
    held: dict[tuple, list] = defaultdict(list)

    def add(holder: str, kind: str, deal, amount, delivered) -> None:
        held[(kind, holder.casefold())].append(
            {
                "link": _deal_link(deal),
                "holder": holder,
                "held_by": kind,
                "property": deal.property_address,
                "client": deal.job.customer.name,
                "delivered": delivered.isoformat() if delivered else None,
                "status": calc.STATUS_WORDS[deal.status],
                "amount": amount,
            }
        )

    for deal, account, received, paid, _last in _trust_deals(db, as_of):
        if received != paid:
            first = min(e.date for e in trust.standing(deal, account.id))
            add(account.name, "This brokerage", deal, _q(received - paid), first)
    not_yet = []
    for row in db.query(EarnestHeld).order_by(EarnestHeld.id):
        if row.released_date and row.released_date <= as_of:
            continue
        if row.delivered_date is None or row.delivered_date > as_of:
            not_yet.append(row)
            continue
        add(
            row.holder_name,
            HOLDER_WORDS[row.holder_kind],
            row.deal,
            _q(row.amount),
            row.delivered_date,
        )
    rows, total = [], ZERO
    # this brokerage's own accounts first, then the others by name
    for key in sorted(held, key=lambda k: (k[0] != "This brokerage", k[1], k[0])):
        mine = held[key]
        amount = _sum(mine, "amount")["amount"]
        total += amount
        rows += mine
        rows.append(
            {
                "holder": f"Total {mine[0]['holder']}",
                "amount": amount,
                "style": "subtotal",
            }
        )
    sections = [
        section(
            "Held",
            [
                col("holder", "Holder"),
                col("held_by", "Who that is"),
                col("property", "Property"),
                col("client", "Client"),
                col("status", "Deal"),
                col("delivered", "Delivered", "date"),
                col("amount", "Amount", "money"),
            ],
            rows,
            {"holder": "Total held", "amount": _q(total)},
            "No earnest money is held.",
        )
    ]
    if not_yet:
        waiting = [
            {
                "link": _deal_link(r.deal),
                "holder": r.holder_name,
                "property": r.deal.property_address,
                "client": r.deal.job.customer.name,
                "amount": _q(r.amount),
            }
            for r in not_yet
        ]
        sections.append(
            section(
                "Not delivered yet",
                [
                    col("holder", "To be held by"),
                    col("property", "Property"),
                    col("client", "Client"),
                    col("amount", "Amount", "money"),
                ],
                waiting,
                {"holder": "Total", **_sum(waiting, "amount")},
            )
        )
    return {"title": "Earnest Money by Holder", **_day(as_of), "sections": sections}


# ---------------------------------------------------------------------------
# The deals' trust ledgers
# ---------------------------------------------------------------------------


def _trust_account(db: Session, account_id: Optional[int]) -> Account:
    """The trust account asked for, or the first by name."""
    q = db.query(Account).join(TrustAccount, TrustAccount.account_id == Account.id)
    if account_id is not None:
        q = q.filter(Account.id == account_id)
    account = q.order_by(Account.name).first()
    if account is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "No bank account is marked as a trust account yet. Mark one under "
                "Brokerage, Trust Accounts."
                if account_id is None
                else "That is not a trust account."
            ),
        )
    return account


def trust_balances(
    db: Session,
    as_of: date,
    account_id: Optional[int] = None,
    include_zero: bool = False,
) -> dict:
    account = _trust_account(db, account_id)
    rows = [
        {
            "link": _deal_link(deal),
            "deal_id": deal.id,
            "property": deal.property_address,
            "client": deal.job.customer.name,
            "status": calc.STATUS_WORDS[deal.status],
            "last": last.isoformat(),
            "received": received,
            "paid": paid,
            "balance": _q(received - paid),
        }
        for deal, _account, received, paid, last in _trust_deals(db, as_of, account.id)
        if include_zero or received != paid
    ]
    return {
        "title": "Trust Balances by Deal",
        "account_id": account.id,
        "account_name": account.name,
        **_day(as_of),
        "sections": [
            section(
                account.name,
                [
                    col("property", "Property"),
                    col("client", "Client"),
                    col("status", "Deal"),
                    col("last", "Last entry", "date"),
                    col("received", "Received", "money"),
                    col("paid", "Paid out", "money"),
                    col("balance", "Balance", "money"),
                ],
                rows,
                {"property": "Total", **_sum(rows, "received", "paid", "balance")},
                "No deal has money in this account.",
            )
        ],
    }


def trust_ledger(db: Session, deal_id: int) -> dict:
    """One deal's receipts and payments with a running balance, a section for
    each trust account it has used. Void entries are listed and add nothing."""
    deal = db.get(BrokerageDeal, deal_id)
    if deal is None:
        raise HTTPException(status_code=404, detail="Deal not found")
    lease = deal.deal_type == "lease"
    columns = [
        col("date", "Date", "date"),
        col("what", "What"),
        col("party", "From or to"),
        col("reference", "Check or reference"),
        col("received", "Received", "money"),
        col("paid", "Paid out", "money"),
        col("running", "Balance", "money"),
    ]
    sections = []
    for account_id, entries in trust.ledger(deal).items():
        rows = []
        for r in entries:
            e = r.entry
            words = trust.kind_words(e.kind, lease)
            rows.append(
                {
                    "link": f"/#/journal/{e.transaction_id}",
                    "date": e.date.isoformat(),
                    "what": f"{words} (void)" if e.voided else words,
                    "party": e.party or (e.to_account.name if e.to_account else ""),
                    "reference": e.reference or "",
                    "received": (
                        _q(e.amount) if e.kind == "receipt" and not e.voided else None
                    ),
                    "paid": (
                        _q(e.amount) if e.kind != "receipt" and not e.voided else None
                    ),
                    "running": r.running,
                    "style": "void" if e.voided else "",
                }
            )
        total = _sum(rows, "received", "paid")
        sections.append(
            section(
                db.get(Account, account_id).name,
                columns,
                rows,
                {"date": "Total", **total, "running": trust.balance(deal, account_id)},
            )
        )
    return {
        "title": f"Trust Ledger: {deal.property_address}",
        "deal_id": deal.id,
        **_day(date.today()),
        "sections": sections
        or [section("Trust ledger", columns, [], None, "No money was held in trust.")],
    }


# ---------------------------------------------------------------------------
# The three-way reconciliation
# ---------------------------------------------------------------------------


def _outstanding(db: Session, recon: Reconciliation) -> tuple[Decimal, list[dict]]:
    """The statement's balance, and what the books have that it does not."""
    data = reconciliation_report(db, recon)
    lines = [
        item
        for side in ("increase", "decrease")
        for item in data["uncleared"][side]["items"]
    ]
    found = {
        ln.id: ln
        for ln in db.query(TransactionLine).filter(
            TransactionLine.id.in_([i["line_id"] for i in lines])
        )
    }
    # an entry and its void, neither on the statement, are nothing outstanding
    voided = voided_transaction_ids(db, {ln.transaction_id for ln in found.values()})
    here = {ln.transaction_id for ln in found.values()}
    gone = set()
    for ln in found.values():
        txn = ln.transaction
        if (txn.source_type or "").endswith("_void") and txn.source_id in (
            voided & here
        ):
            gone |= {txn.id, txn.source_id}
    rows = []
    for item in lines:
        ln = found[item["line_id"]]
        if ln.transaction_id in gone:
            continue
        amount = dec(ln.debit) - dec(ln.credit)
        words = "Deposit" if amount > 0 else "Payment"
        rows.append(
            {
                "link": source_link(ln.transaction),
                "date": item["date"],
                "what": f"{words} not on the statement: "
                f"{item['payee'] or item['description']}",
                "reference": item["reference"],
                "amount": _q(amount),
            }
        )
    return _q(recon.statement_balance), sorted(rows, key=lambda r: r["date"])


def _on_no_deal(db: Session, account: Account, as_of: date) -> list[dict]:
    """What is on the account in the books and on no deal's ledger."""
    marked = db.query(TrustAccount).filter_by(account_id=account.id).one()
    lines = (
        db.query(TransactionLine)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.account_id == account.id, Transaction.date <= as_of)
        .order_by(Transaction.date, Transaction.id)
    )
    before, rows = ZERO, []
    for ln in lines:
        txn = ln.transaction
        if (txn.source_type or "") in trust._POSTING:
            continue
        amount = dec(ln.debit) - dec(ln.credit)
        if txn.id <= marked.last_transaction_id:
            before += amount
            continue
        rows.append(
            {
                "link": f"/#/journal/{txn.id}",
                "date": txn.date.isoformat(),
                "what": f"On no deal's ledger: {source_word(txn.source_type)}, "
                f"{txn.description or ''}".rstrip(", "),
                "reference": txn.reference or "",
                "amount": _q(amount),
            }
        )
    if before:
        rows.insert(
            0,
            {
                "date": None,
                "what": "Entered before it was marked as a trust account",
                "reference": "",
                "amount": _q(before),
            },
        )
    return rows


def three_way(
    db: Session, account_id: Optional[int] = None, as_of: Optional[date] = None
) -> dict:
    """The bank statement, the books and the deals' ledgers on one day: the
    day of the newest completed bank reconciliation of the account up to
    ``as_of``. With none yet, the books and the ledgers on ``as_of``."""
    as_of = as_of or date.today()
    account = _trust_account(db, account_id)
    recon = (
        db.query(Reconciliation)
        .filter(
            Reconciliation.account_id == account.id,
            Reconciliation.status == ReconciliationStatus.COMPLETED,
            Reconciliation.statement_date <= as_of,
        )
        .order_by(Reconciliation.statement_date.desc(), Reconciliation.id.desc())
        .first()
    )
    on = recon.statement_date if recon else as_of
    book = trust.book_balance(db, account, on)
    ledgers = trust.held_in(db, account.id, on)
    # the brokerage's own money there: named only where there has been some
    own = trust.own_balance(db, account.id, on)
    has_own = bool(trust.own_entries(db, account.id))
    statement, not_on_statement = None, []
    notes = []
    if recon is not None:
        statement, not_on_statement = _outstanding(db, recon)
        rest = _q(book - statement - _sum(not_on_statement, "amount")["amount"])
        if rest:
            not_on_statement.append(
                {
                    "date": None,
                    "what": "Changed in the books after the statement was reconciled",
                    "reference": "",
                    "amount": rest,
                }
            )
    else:
        notes.append(
            f"No bank statement of {account.name} has been reconciled up to "
            f"{date_text(as_of)}. Reconcile it under Banking to compare all three."
        )
    no_deal = _on_no_deal(db, account, on)
    rest = _q(book - ledgers - own - _sum(no_deal, "amount")["amount"])
    if rest:
        no_deal.append(
            {
                "date": None,
                "what": "A deal's ledger and its entry in the books are not the same",
                "reference": "",
                "amount": rest,
            }
        )
    held = _q(ledgers + own)
    agree = statement is not None and statement == book == held
    figures = [
        {"label": "Bank statement balance", "amount": statement},
        {"label": "Balance in the books", "amount": book},
        {"label": "Total of the deals' ledgers", "amount": ledgers},
    ]
    if has_own:
        figures += [
            {"label": "The brokerage's own funds", "amount": own},
            {"label": "Deals' ledgers and own funds together", "amount": held},
        ]
    explained = [
        col("date", "Date", "date"),
        col("what", "What"),
        col("reference", "Check or reference"),
        col("amount", "Amount", "money"),
    ]
    sections = [
        section(
            "The three balances",
            [col("label", "The three balances"), col("amount", "Amount", "money")],
            figures,
        )
    ]
    if statement is not None:
        sections.append(
            section(
                "From the bank statement to the books",
                explained,
                not_on_statement,
                {"date": "Difference", "amount": _q(book - statement)},
                "No difference.",
            )
        )
    sections.append(
        section(
            "From the deals' ledgers to the books",
            explained,
            no_deal,
            {"date": "Difference", "amount": _q(book - held)},
            "No difference.",
        )
    )
    deals = [
        {
            "link": _deal_link(deal),
            "property": deal.property_address,
            "client": deal.job.customer.name,
            "balance": _q(received - paid),
        }
        for deal, _a, received, paid, _last in _trust_deals(db, on, account.id)
        if received != paid
    ]
    sections.append(
        section(
            "The deals' ledgers",
            [
                col("property", "Property"),
                col("client", "Client"),
                col("balance", "Balance", "money"),
            ],
            deals,
            {"property": "Total", "balance": ledgers},
            "No deal has money in this account.",
        )
    )
    if agree:
        notes.append("All three agree.")
    elif statement is not None:
        notes.append("The three do not agree. Each difference is listed below.")
    return {
        "title": f"Three-Way Reconciliation: {account.name}",
        "account_id": account.id,
        "period": (
            f"Statement ending {date_text(on)}" if recon else f"As of {date_text(on)}"
        ),
        "as_of": as_of.isoformat(),
        "statement_date": recon.statement_date.isoformat() if recon else None,
        "statement_balance": statement,
        "book_balance": book,
        "ledger_total": ledgers,
        "own_funds": own,
        "agree": agree,
        "notes": notes,
        "sections": sections,
    }
