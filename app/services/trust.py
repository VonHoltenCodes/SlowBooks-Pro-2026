"""Money a brokerage holds for others (#1696): the trust account, each deal's
ledger in it, and the three figures that must agree.

A bank account is marked as a trust account. From then on only a deal's own
receipts and payments post to it: create_journal_entry asks
refuse_outside_a_deal first, so every other part of the program that spends
from, deposits to or corrects a bank account refuses it with a sentence.

What each one posts, dated the day it happened:

    receipt     DR the trust account            CR Earnest Money Held in Trust
    payment     DR Earnest Money Held in Trust  CR the trust account
    commission  DR Earnest Money Held in Trust  CR the trust account
                DR the operating account        CR Commission Due from Trust

Money held for others is a liability, never income. The brokerage's own
commission is income when the deal closes: the closing debits Commission Due
from Trust for the part it takes out of what it holds, and moving that money
to the operating account clears it.

A deal's ledger is per trust account and is never below zero on any day,
receipts of a day counted before its payments. That is checked when a payment
is entered, whatever its date, and when a receipt is voided. A void is the
house void: the original stays and its mirror image is posted.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.brokerage import BrokerageDeal, TrustAccount, TrustEntry
from app.models.transactions import Transaction
from app.services import system_accounts
from app.services.accounting import _q, create_journal_entry
from app.services.bank_register import balance_as_of, date_text
from app.services.brokerage import ZERO, BrokerageProblem, dec, usd

RECEIPT, PAYMENT, COMMISSION = "trust_receipt", "trust_payment", "trust_commission"
SOURCES = frozenset({RECEIPT, PAYMENT, COMMISSION})
_POSTING = SOURCES | {f"{s}_void" for s in SOURCES}

LIABILITY = system_accounts.brokerage("2250")
DUE_FROM_TRUST = system_accounts.brokerage("1250")

HOW_TO = (
    "Money goes in and out of it on a deal's own ledger: Brokerage, Deals, open "
    "the deal, Earnest Money."
)


# ---------------------------------------------------------------------------
# The rule every posting is held to
# ---------------------------------------------------------------------------


def trust_account_ids(db: Session) -> set[int]:
    return {row[0] for row in db.query(TrustAccount.account_id)}


def refuse_outside_a_deal(
    db: Session, account_ids: Iterable[Optional[int]], source_type: Optional[str]
) -> None:
    """Refuse to post to a trust account, or to what is owed out of it, from
    anywhere but a deal's ledger. Nothing is asked of a company with no trust
    account beyond whether it has one."""
    if (source_type or "") in _POSTING:
        return
    trust = trust_account_ids(db)
    if not trust:
        return
    ids = {int(i) for i in account_ids if i is not None}
    held = ids & trust
    if held:
        account = db.get(Account, min(held))
        raise HTTPException(
            status_code=409,
            detail=f"{account.name} is a trust account: it holds money that belongs "
            f"to others, so it can't be used here. {HOW_TO}",
        )
    owed = system_accounts.find(db, LIABILITY)
    if owed is not None and owed.id in ids:
        raise HTTPException(
            status_code=409,
            detail=f"{owed.name} is what the deals' trust ledgers add up to, so "
            f"nothing else is posted to it. {HOW_TO}",
        )


def refuse_account_change(db: Session, account: Account, fields: dict) -> None:
    """A trust account keeps its kind, and stays active while it holds money."""
    if account.id not in trust_account_ids(db):
        return
    if any(
        key in fields and fields[key] != getattr(account, key)
        for key in ("bank_kind", "account_type")
    ):
        raise HTTPException(
            status_code=409,
            detail=f"{account.name} is a trust account, so it stays a bank account.",
        )
    if fields.get("is_active") is False and account.is_active:
        held = held_in(db, account.id)
        if held:
            raise HTTPException(
                status_code=409,
                detail=f"{account.name} holds {usd(held)} for others, so it can't "
                "be made inactive.",
            )


# ---------------------------------------------------------------------------
# Trust accounts
# ---------------------------------------------------------------------------


def book_balance(db: Session, account: Account, as_of: Optional[date] = None):
    return _q(balance_as_of(db, account, as_of or date.max)[0])


def held_in(db: Session, account_id: int, as_of: Optional[date] = None) -> Decimal:
    """What the deals' ledgers in one trust account add up to."""
    q = db.query(TrustEntry).filter_by(account_id=account_id, voided=False)
    if as_of is not None:
        q = q.filter(TrustEntry.date <= as_of)
    return _q(sum((signed(e) for e in q), ZERO))


def mark(db: Session, account_id: int) -> TrustAccount:
    """Make a bank account a trust account. It has to be empty: money already
    in it belongs to no deal's ledger."""
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.bank_kind != "bank":
        raise BrokerageProblem("Only a bank account can be a trust account.")
    if not account.is_active:
        raise BrokerageProblem(f"{account.name} is inactive. Make it active first.")
    if db.query(TrustAccount).filter_by(account_id=account.id).first():
        raise BrokerageProblem(f"{account.name} is already a trust account.")
    balance = book_balance(db, account)
    if balance:
        raise BrokerageProblem(
            f"{account.name} has a balance of {usd(balance)} that is on no deal's "
            "ledger. Move it to another account with a journal entry, mark this "
            "account, then enter a receipt on each deal for the money held for it."
        )
    row = TrustAccount(
        account_id=account.id,
        last_transaction_id=db.query(func.max(Transaction.id)).scalar() or 0,
    )
    db.add(row)
    db.flush()
    return row


def unmark_refusal(db: Session, row: TrustAccount) -> str:
    if db.query(TrustEntry.id).filter_by(account_id=row.account_id).first():
        return (
            f"{row.account.name} has receipts and payments on deals' ledgers, so it "
            "stays a trust account."
        )
    return ""


# ---------------------------------------------------------------------------
# A deal's ledger
# ---------------------------------------------------------------------------


def signed(entry: TrustEntry) -> Decimal:
    amount = dec(entry.amount)
    return amount if entry.kind == "receipt" else -amount


def _in_order(entries: Iterable[TrustEntry]) -> list[TrustEntry]:
    """By day, the day's receipts before its payments."""
    return sorted(
        entries, key=lambda e: (e.date, e.kind != "receipt", e.id or float("inf"))
    )


def standing(deal: BrokerageDeal, account_id: Optional[int] = None):
    return [
        e
        for e in deal.trust_entries
        if not e.voided and account_id in (None, e.account_id)
    ]


def balance(
    deal: BrokerageDeal, account_id: Optional[int] = None, on: Optional[date] = None
) -> Decimal:
    rows = (e for e in standing(deal, account_id) if on is None or e.date <= on)
    return _q(sum((signed(e) for e in rows), ZERO))


def _first_day_below_zero(entries: Iterable[TrustEntry]) -> Optional[date]:
    running = ZERO
    for e in _in_order(entries):
        running += signed(e)
        if running < 0:
            return e.date
    return None


@dataclass(frozen=True)
class LedgerRow:
    entry: TrustEntry
    running: Decimal


def ledger(
    deal: BrokerageDeal, account_id: Optional[int] = None
) -> dict[int, list[LedgerRow]]:
    """{trust account id: its rows, oldest first, with the running balance}.
    A void row is listed and moves nothing."""
    by_account: dict[int, list[TrustEntry]] = defaultdict(list)
    for e in deal.trust_entries:
        if account_id in (None, e.account_id):
            by_account[e.account_id].append(e)
    out = {}
    for key, entries in by_account.items():
        running, rows = ZERO, []
        for e in _in_order(entries):
            if not e.voided:
                running += signed(e)
            rows.append(LedgerRow(e, _q(running)))
        out[key] = rows
    return out


def commission_due(deal: BrokerageDeal) -> Decimal:
    """What a closed deal's commission still has to come out of trust."""
    if deal.status != "closed":
        return ZERO
    moved = sum((dec(e.amount) for e in standing(deal) if e.kind == "commission"), ZERO)
    return _q(dec(deal.commission_from_trust) - moved)


def kind_words(entry_kind: str, lease: bool) -> str:
    return {
        "receipt": "Received",
        "closing": "Paid to the closing company",
        "refund": f"Returned to the {'tenant' if lease else 'buyer'}",
        "default": f"Paid to the {'landlord' if lease else 'seller'}",
        "other": "Paid to someone else",
        "commission": "Commission to the brokerage",
    }[entry_kind]


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------


def _operating(db: Session, account_id: Optional[int]) -> Account:
    account = db.get(Account, account_id) if account_id else None
    if (
        account is None
        or account.bank_kind != "bank"
        or account.id in trust_account_ids(db)
    ):
        raise BrokerageProblem(
            "Choose the operating bank account the commission is moved to."
        )
    if not account.is_active:
        raise BrokerageProblem(f"{account.name} is inactive. Choose another account.")
    return account


def _refuse_overdrawn(deal: BrokerageDeal, new: TrustEntry, account: Account) -> None:
    before = standing(deal, account.id)
    there = balance(deal, account.id, new.date)
    if dec(new.amount) > there:
        raise BrokerageProblem(
            f"This deal has {usd(there)} in {account.name} on "
            f"{date_text(new.date)}, so {usd(new.amount)} can't be paid out of it."
        )
    day = _first_day_below_zero([*before, new])
    if day is not None:
        raise BrokerageProblem(
            f"Paying {usd(new.amount)} on {date_text(new.date)} would take this "
            f"deal's ledger below zero on {date_text(day)}, after the payments "
            "already entered."
        )


def _refuse_commission(deal: BrokerageDeal, amount: Decimal) -> None:
    if deal.status != "closed":
        raise BrokerageProblem(
            "The commission is the brokerage's once the deal closes. Close the deal "
            "first, then move it."
        )
    due = commission_due(deal)
    if amount > due:
        if not dec(deal.commission_from_trust):
            raise BrokerageProblem(
                "This deal closed with none of its commission coming out of trust. "
                "Reopen it, enter the amount under Commission from trust, and close "
                "it again."
            )
        raise BrokerageProblem(
            f"{usd(due)} of this deal's commission is still to come out of trust, "
            f"so {usd(amount)} can't be moved."
        )


def enter(
    db: Session,
    deal: BrokerageDeal,
    *,
    kind: str,
    account_id: int,
    on: date,
    amount: Decimal,
    party: Optional[str] = None,
    reference: Optional[str] = None,
    memo: Optional[str] = None,
    to_account_id: Optional[int] = None,
) -> TrustEntry:
    """Post one receipt or payment on the deal's ledger. Flushes; the caller
    commits."""
    # one at a time on a deal, so two payments can't both see the same balance
    db.query(BrokerageDeal.id).filter_by(id=deal.id).with_for_update().one()
    db.expire(deal, ["trust_entries"])
    if account_id not in trust_account_ids(db):
        raise BrokerageProblem("Choose a trust account.")
    account = db.get(Account, account_id)
    if not account.is_active:
        raise BrokerageProblem(f"{account.name} is inactive. Make it active first.")
    amount = _q(amount)
    entry = TrustEntry(
        account_id=account.id,
        kind=kind,
        date=on,
        amount=amount,
        party=None if kind == "commission" else party,
        reference=reference,
        memo=memo,
        voided=False,
    )
    where = deal.property_address
    if kind == "receipt":
        source, words = RECEIPT, f"Earnest money from {party}, {where}"
    elif kind == "commission":
        source, words = COMMISSION, f"Commission from trust, {where}"
        _refuse_commission(deal, amount)
        entry.to_account_id = _operating(db, to_account_id).id
        _refuse_overdrawn(deal, entry, account)
    else:
        source, words = PAYMENT, f"Earnest money to {party}, {where}"
        _refuse_overdrawn(deal, entry, account)
    owed = system_accounts.ensure(db, LIABILITY).id

    def line(acct: int, debit=ZERO, credit=ZERO) -> dict:
        return {
            "account_id": acct,
            "debit": debit,
            "credit": credit,
            "description": words,
        }

    if kind == "receipt":
        lines = [line(account.id, debit=amount), line(owed, credit=amount)]
    else:
        lines = [line(owed, debit=amount), line(account.id, credit=amount)]
    if kind == "commission":
        due = system_accounts.ensure(db, DUE_FROM_TRUST).id
        lines += [line(entry.to_account_id, debit=amount), line(due, credit=amount)]
    txn = create_journal_entry(
        db,
        on,
        words,
        lines,
        source_type=source,
        source_id=deal.id,
        reference=reference or "",
    )
    entry.transaction_id = txn.id
    deal.trust_entries.append(entry)
    db.flush()
    return entry


def void_refusal(entry: TrustEntry) -> str:
    """Why an entry can't be voided now; "" when it can."""
    if entry.voided:
        return "This entry is already void."
    if entry.kind != "receipt":
        return ""
    rest = [e for e in standing(entry.deal, entry.account_id) if e.id != entry.id]
    day = _first_day_below_zero(rest)
    if day is not None:
        return (
            "Money from this receipt has been paid out: without it the deal's "
            f"ledger would be below zero on {date_text(day)}. Void the payment "
            "first."
        )
    return ""


def void(db: Session, entry: TrustEntry) -> None:
    """Reverse an entry on the day it was posted. Flushes; the caller
    commits."""
    from app.services.bank_posting import void_document

    db.query(BrokerageDeal.id).filter_by(id=entry.deal_id).with_for_update().one()
    db.expire(entry.deal, ["trust_entries"])
    db.refresh(entry)
    why = void_refusal(entry)
    if why:
        raise BrokerageProblem(why)
    txn = db.get(Transaction, entry.transaction_id)
    reversal = void_document(db, txn, f"{txn.source_type}_void")
    entry.voided = True
    entry.void_transaction_id = reversal.id
    db.flush()
