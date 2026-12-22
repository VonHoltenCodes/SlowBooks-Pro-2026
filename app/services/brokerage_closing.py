"""Closing a deal, and reopening it (#1696): what a commission statement
posts, and taking it back.

A closing is one entry and a bill for each party paid afterwards, saved all
together or not at all:

    Undeposited Funds (or a bank)  what the closing company pays the brokerage
    Commission Due from Trust      what the brokerage takes out of the money it
                                   holds for the deal (trust.py moves it)
    Agent Commissions              what it paid agents itself, and what the
                                   brokerage kept of a commission toward what
                                   the agent owes
    Referral Fees Paid             what it paid another brokerage itself
        Commission Income              the whole commission of the side
        Agent Charges Income           the charges taken

    a bill per payee               Agent Commissions, Referral Fees Paid or
        Accounts Payable           Franchise and Deal Fees, on the deal's job

So a commission paid at the closing table is income and expense and never
touches a bank account, and Pay Bills pays everyone else. Everything but the
charges carries the deal's job.

Reopening voids the bills and reverses the entry as any other document is
voided, so both stay in the ledger and the audit log, and gives the agents'
charges back. It is refused while a bill is paid or the check deposited.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.bills import Bill, BillStatus
from app.models.brokerage import (
    AgentCharge,
    AgentChargeTaken,
    BrokerageAgent,
    BrokerageDeal,
    DealBill,
)
from app.models.contacts import Customer
from app.models.items import Item, ItemType
from app.models.transactions import Transaction
from app.services import system_accounts, trust
from app.services.accounting import _q, create_journal_entry, get_undeposited_funds_id
from app.services.bank_posting import assert_not_reconciled, void_document
from app.services.bank_register import date_text
from app.services.brokerage import (
    ZERO,
    BrokerageProblem,
    dec,
    open_charges,
    statement,
    usd,
)
from app.services.closing_date import check_closing_date

SOURCE = "commission_closing"
VOID_SOURCE = "commission_closing_void"

# what a payable is expensed to, by the word the statement gives it
EXPENSE_NUMBER = {"agent": "5700", "referral": "5710", "fee": "5720"}
CHARGE_ITEM = "Agent charges"


def _account(db: Session, number: str) -> int:
    return system_accounts.ensure(db, system_accounts.brokerage(number)).id


def closed_deal_of_bill(db: Session, bill_id: int) -> Optional[BrokerageDeal]:
    """The closed deal whose closing made this bill, or None."""
    return (
        db.query(BrokerageDeal)
        .join(DealBill, DealBill.deal_id == BrokerageDeal.id)
        .filter(DealBill.bill_id == bill_id, BrokerageDeal.status == "closed")
        .first()
    )


def standing_bills(deal: BrokerageDeal) -> list[Bill]:
    return [b.bill for b in deal.bills if b.bill.status != BillStatus.VOID]


def _received_into(db: Session, account_id: Optional[int]) -> int:
    """The account the closing company's check goes to: Undeposited Funds,
    or a bank account."""
    waiting = get_undeposited_funds_id(db)
    if account_id is None or account_id == waiting:
        return waiting
    from app.models.accounts import Account
    from app.services.undeposited_funds import refuse_inactive_deposit_account

    acct = db.get(Account, account_id)
    if acct is None or acct.bank_kind != "bank":
        raise BrokerageProblem(
            "Choose Undeposited Funds or a bank account for the commission check."
        )
    refuse_inactive_deposit_account(db, account_id)
    return account_id


def close(
    db: Session, deal: BrokerageDeal, on: date, deposit_account_id: Optional[int] = None
) -> dict:
    """Post the deal's commission statement and mark it closed. Flushes; the
    caller commits, or rolls all of it back."""
    from app.routes.bills import enter_bill
    from app.schemas.bills import BillCreate, BillLineCreate
    from app.services.benefits_engine import _free_bill_number

    if deal.status == "closed":
        raise BrokerageProblem("This deal is already closed.")
    if deal.status != "pending":
        raise BrokerageProblem("This deal fell through. Make it pending to close it.")
    check_closing_date(db, on)
    figured = statement(db, deal, on)
    received_id = _received_into(db, deposit_account_id)
    from_trust = dec(figured["from_trust"])
    held = trust.balance(deal, on=on)
    if from_trust > held:
        raise BrokerageProblem(
            f"{usd(from_trust)} of the commission is to come out of trust, and "
            f"this deal has {usd(held)} there on {date_text(on)}. Change "
            "Commission from trust on the deal, or enter the receipt first."
        )
    job_id, where = deal.job_id, deal.property_address

    if deal.close_seq is None:
        last = db.query(func.max(BrokerageDeal.close_seq)).scalar()
        deal.close_seq = (last or 0) + 1

    # the closing's own entry
    debits: dict[int, Decimal] = {}
    for p in figured["payables"]:
        if p["paid_at_closing"]:
            acct = _account(db, EXPENSE_NUMBER[p["account"]])
            debits[acct] = debits.get(acct, ZERO) + dec(p["amount"])
    charges = dec(figured["charges_total"])
    if charges:
        acct = _account(db, "5700")
        debits[acct] = debits.get(acct, ZERO) + charges
    lines = []
    if dec(figured["from_closing"]):
        lines.append(
            {
                "account_id": received_id,
                "debit": dec(figured["from_closing"]),
                "credit": ZERO,
                "description": f"Commission, {where}",
            }
        )
    if from_trust:
        lines.append(
            {
                "account_id": _account(db, "1250"),
                "debit": from_trust,
                "credit": ZERO,
                "description": f"Commission, {where}",
            }
        )
    for acct, amount in debits.items():
        lines.append(
            {
                "account_id": acct,
                "debit": amount,
                "credit": ZERO,
                "description": f"Commission, {where}",
                "job_id": job_id,
            }
        )
    lines.append(
        {
            "account_id": _account(db, "4500"),
            "debit": ZERO,
            "credit": dec(figured["gross"]),
            "description": f"Commission, {where}",
            "job_id": job_id,
        }
    )
    for a in figured["agents"]:
        for c in a["charges"]:
            lines.append(
                {
                    "account_id": _account(db, "4510"),
                    "debit": ZERO,
                    "credit": dec(c["amount"]),
                    "description": f"{c['description']}, {a['name']}",
                }
            )
            db.add(
                AgentChargeTaken(
                    charge_id=c["charge_id"], deal_id=deal.id, amount=dec(c["amount"])
                )
            )
    txn = create_journal_entry(
        db,
        on,
        f"Commission closing: {where}",
        lines,
        source_type=SOURCE,
        source_id=deal.id,
        reference=f"DEAL-{deal.id}",
    )
    deal.transaction_id = txn.id

    # a bill for each party the brokerage pays
    owed: dict[int, list[dict]] = {}
    for p in figured["payables"]:
        if not p["paid_at_closing"]:
            owed.setdefault(p["vendor_id"], []).append(p)
    for vendor_id, rows in owed.items():
        bill = enter_bill(
            BillCreate(
                vendor_id=vendor_id,
                bill_number=_free_bill_number(db, vendor_id, f"COMM-{deal.id}"),
                date=on,
                terms="Due on Receipt",
                job_id=job_id,
                notes=f"Commission closing: {where}",
                lines=[
                    BillLineCreate(
                        account_id=_account(db, EXPENSE_NUMBER[p["account"]]),
                        job_id=job_id,
                        description=f"{p['label']}, {where}",
                        quantity=1,
                        rate=float(dec(p["amount"])),
                    )
                    for p in rows
                ],
            ),
            db,
        )
        deal.bills.append(DealBill(bill=bill))

    by_id = {a["deal_agent_id"]: a for a in figured["agents"]}
    for row in deal.agents:
        a = by_id[row.id]
        row.split_commission = dec(a["split_commission"])
        row.split_company_share = dec(a["split_company_share"])
        row.net_amount = dec(a["net"])
    deal.status = "closed"
    deal.closed_date = on
    deal.statement = json.dumps(figured)
    deal.job.status = "closed"
    deal.job.closed_on = on
    deal.job.end_date = on
    db.flush()
    _forget_the_charges(db, deal)
    return figured


def _forget_the_charges(db: Session, deal: BrokerageDeal) -> None:
    """The agents' charges read again: what is taken has changed."""
    for row in deal.agents:
        for charge in row.agent.charges:
            db.expire(charge, ["taken"])


def reopen_refusal(db: Session, deal: BrokerageDeal) -> str:
    """Why a closed deal can't be reopened now; "" when it can."""
    from app.services.undeposited_funds import _where_is, describe_deposit

    if any(e.kind == "commission" for e in trust.standing(deal)):
        return (
            "This deal's commission was already moved out of trust. Void that on "
            "the deal's Earnest Money first, then reopen the deal."
        )

    paid = [b for b in standing_bills(deal) if dec(b.amount_paid) > 0]
    if paid:
        names = ", ".join(f"{b.bill_number} to {b.vendor.name}" for b in paid)
        one = len(paid) == 1
        return (
            f"{'Bill' if one else 'Bills'} {names} {'is' if one else 'are'} already "
            f"paid, in whole or in part. Void the "
            f"{'payment' if one else 'payments'} first, then reopen the deal."
        )
    txn = db.get(Transaction, deal.transaction_id) if deal.transaction_id else None
    if txn is not None:
        kind, deposit = _where_is(db, None, txn)
        if kind == "deposit":
            return (
                "This deal's commission check is in "
                f"{describe_deposit(db, deposit)}. Void that deposit first, then "
                "reopen the deal."
            )
        if kind == "deposited":
            return (
                "This deal's commission check was already deposited. Void the "
                "deposit that took it first, then reopen the deal."
            )
    return ""


def reopen(db: Session, deal: BrokerageDeal) -> None:
    """Take back what the closing posted: each bill voided and the entry
    reversed, on the day they were posted. The deal is pending again, with
    its closing date kept for the next closing. Flushes; the caller commits."""
    from app.routes.bills import reverse_bill

    if deal.status != "closed":
        raise BrokerageProblem("This deal is not closed.")
    why = reopen_refusal(db, deal)
    if why:
        raise BrokerageProblem(why)
    txn = db.get(Transaction, deal.transaction_id)
    assert_not_reconciled(txn)
    check_closing_date(db, deal.closed_date)
    for bill in standing_bills(deal):
        reverse_bill(bill, db)
    void_document(db, txn, VOID_SOURCE)
    for row in db.query(AgentChargeTaken).filter_by(deal_id=deal.id):
        db.delete(row)
    for row in deal.agents:
        row.split_commission = row.split_company_share = row.net_amount = None
    deal.status = "pending"
    deal.transaction_id = None
    deal.statement = None
    deal.job.status = "in_progress"
    deal.job.closed_on = None
    deal.job.end_date = None
    db.flush()
    _forget_the_charges(db, deal)


# ---------------------------------------------------------------------------
# Billing what an agent owes
# ---------------------------------------------------------------------------


def _agents_customer(db: Session, agent: BrokerageAgent) -> Customer:
    """The customer an agent's charges are invoiced to: the one chosen on
    the agent, one of the same name, or a new one with the vendor's address."""
    if agent.customer_id:
        return db.get(Customer, agent.customer_id)
    from app.services.jobs_service import find_customer

    vendor = agent.vendor
    customer = find_customer(db, vendor.name)
    if customer is None:
        customer = Customer(
            name=vendor.name,
            email=vendor.email,
            phone=vendor.phone,
            bill_address1=vendor.address1,
            bill_address2=vendor.address2,
            bill_city=vendor.city,
            bill_state=vendor.state,
            bill_zip=vendor.zip,
        )
        db.add(customer)
        db.flush()
    agent.customer_id = customer.id
    return customer


def _charge_item(db: Session) -> Item:
    """The item a billed charge is sold as: its income is the account the
    charges taken from commissions go to."""
    income = _account(db, "4510")
    item = (
        db.query(Item)
        .filter(Item.name == CHARGE_ITEM, Item.income_account_id == income)
        .first()
    )
    if item is None:
        item = Item(
            name=CHARGE_ITEM,
            item_type=ItemType.SERVICE,
            description="What an agent owes the brokerage",
            income_account_id=income,
            is_taxable=False,
        )
        db.add(item)
    item.is_active = True
    db.flush()
    return item


def bill_charges(
    db: Session, agent: BrokerageAgent, charge_ids: list[int], on: date
) -> int:
    """An invoice to the agent for what is still owed on these charges. The
    invoice is posted by the invoice's own path, which commits. Returns its
    id."""
    from app.routes.invoices.crud import post_invoice
    from app.schemas.invoices import InvoiceCreate, InvoiceLineCreate

    wanted = set(charge_ids)
    rows: list[tuple[AgentCharge, Decimal]] = [
        (c, owed) for c, owed in open_charges(agent) if c.id in wanted
    ]
    if not rows or len(rows) != len(wanted):
        raise BrokerageProblem(
            "Choose charges that are still owed. One of these has been taken out "
            "of a commission or billed already."
        )
    customer, item = _agents_customer(db, agent), _charge_item(db)
    response = post_invoice(
        InvoiceCreate(
            customer_id=customer.id,
            date=on,
            tax_rate=0,
            lines=[
                InvoiceLineCreate(
                    item_id=item.id,
                    description=c.description,
                    quantity=1,
                    rate=_q(owed),
                    is_taxable=False,
                    line_order=n,
                )
                for n, (c, owed) in enumerate(rows)
            ],
        ),
        db,
    )
    for charge, owed in rows:
        # a void invoice it was on before is replaced
        charge.invoice_id = response.id
        charge.billed_amount = owed
    db.commit()
    return response.id
