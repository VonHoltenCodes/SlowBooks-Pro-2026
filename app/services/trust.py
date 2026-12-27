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

The brokerage's own money, kept in the account to cover the bank's service
charges, is on no deal: it has a ledger of its own, and is the brokerage's
asset in the trust account, not a liability:

    put in          DR the trust account        CR the operating account, or
                                                   the owner's equity account
    service charge  DR an expense account       CR the trust account
    taken out       DR the operating account    CR the trust account

So the account's balance is the deals' ledgers and the brokerage's own funds
together. The bank takes its charge whatever is there, so a charge may take
the brokerage's own funds below zero; taking money out may not.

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

from app.models.accounts import Account, AccountType
from app.models.brokerage import (
    OWN_KINDS,
    BrokerageDeal,
    TrustAccount,
    TrustEntry,
    TrustOwnEntry,
)
from app.models.transactions import Transaction
from app.services import system_accounts
from app.services.accounting import _q, create_journal_entry
from app.services.bank_register import balance_as_of, date_text
from app.services.brokerage import ZERO, BrokerageProblem, dec, usd

RECEIPT, PAYMENT, COMMISSION = "trust_receipt", "trust_payment", "trust_commission"
OWN_SOURCES = {kind: f"trust_own_{kind}" for kind in OWN_KINDS}
SOURCES = frozenset({RECEIPT, PAYMENT, COMMISSION, *OWN_SOURCES.values()})
_POSTING = SOURCES | {f"{s}_void" for s in SOURCES}

LIABILITY = system_accounts.brokerage("2250")
DUE_FROM_TRUST = system_accounts.brokerage("1250")

HOW_TO = (
    "Money goes in and out of it on a deal's own ledger: Brokerage, Deals, open "
    "the deal, Earnest Money. The brokerage's own funds and the bank's service "
    "charges go under Brokerage, Trust Accounts, open the account."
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
        own = own_balance(db, account.id)
        if own:
            raise HTTPException(
                status_code=409,
                detail=f"{account.name} has {usd(own)} of the brokerage's own funds "
                "in it, so it can't be made inactive.",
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


def own_balance(db: Session, account_id: int, as_of: Optional[date] = None) -> Decimal:
    """The brokerage's own money in a trust account."""
    q = db.query(TrustOwnEntry).filter_by(account_id=account_id, voided=False)
    if as_of is not None:
        q = q.filter(TrustOwnEntry.date <= as_of)
    return _q(sum((own_signed(e) for e in q), ZERO))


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
            "account, then enter a receipt on each deal for the money held for it, "
            "and the brokerage's own money on the account's own page."
        )
    row = TrustAccount(
        account_id=account.id,
        last_transaction_id=db.query(func.max(Transaction.id)).scalar() or 0,
    )
    db.add(row)
    db.flush()
    return row


def unmark_refusal(db: Session, row: TrustAccount) -> str:
    if db.query(TrustOwnEntry.id).filter_by(account_id=row.account_id).first():
        return (
            f"{row.account.name} has entries of the brokerage's own funds, so it "
            "stays a trust account."
        )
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


def _operating(
    db: Session,
    account_id: Optional[int],
    ask: str = "Choose the operating bank account the commission is moved to.",
) -> Account:
    account = db.get(Account, account_id) if account_id else None
    if (
        account is None
        or account.bank_kind != "bank"
        or account.id in trust_account_ids(db)
    ):
        raise BrokerageProblem(ask)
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
    **facts,
) -> TrustEntry:
    """Post one receipt or payment on the deal's ledger. ``facts`` are a
    receipt's own (when it was deposited, how it was paid) and post nothing.
    Flushes; the caller commits."""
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
        **(facts if kind == "receipt" else {}),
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


# ---------------------------------------------------------------------------
# The brokerage's own money in a trust account
# ---------------------------------------------------------------------------


def own_signed(entry: TrustOwnEntry) -> Decimal:
    amount = dec(entry.amount)
    return amount if entry.kind == "in" else -amount


def own_words(entry: TrustOwnEntry) -> str:
    return {
        "in": "Put in by the brokerage",
        "fee": "Bank service charge",
        "out": "Taken out by the brokerage",
    }[entry.kind]


def _own_in_order(entries: Iterable[TrustOwnEntry]) -> list[TrustOwnEntry]:
    return sorted(entries, key=lambda e: (e.date, e.kind != "in", e.id or float("inf")))


def own_entries(db: Session, account_id: int) -> list[TrustOwnEntry]:
    q = db.query(TrustOwnEntry).filter_by(account_id=account_id)
    return _own_in_order(q)


def own_ledger(db: Session, account_id: int) -> list[LedgerRow]:
    """The brokerage's own entries, oldest first, with the running balance.
    A void row is listed and moves nothing."""
    running, rows = ZERO, []
    for e in own_entries(db, account_id):
        if not e.voided:
            running += own_signed(e)
        rows.append(LedgerRow(e, _q(running)))
    return rows


def _own_lows(entries: Iterable[TrustOwnEntry]) -> dict[date, Decimal]:
    """Each day's balance at its end."""
    running, out = ZERO, {}
    for e in _own_in_order(entries):
        running += own_signed(e)
        out[e.date] = running
    return out


def _own_day_made_short(before: list, after: list) -> Optional[date]:
    """The first day on or after which ``after`` is below zero where
    ``before`` was not already as low."""
    was = _own_lows(before)
    for day, amount in _own_lows(after).items():
        then = [v for d, v in was.items() if d <= day]
        if amount < 0 and amount < (then[-1] if then else ZERO):
            return day
    return None


def enter_own(
    db: Session,
    row: TrustAccount,
    *,
    kind: str,
    on: date,
    amount: Decimal,
    other_account_id: Optional[int],
    reference: Optional[str] = None,
    memo: Optional[str] = None,
    purpose: str = "",
) -> TrustOwnEntry:
    """Post the brokerage's own money into or out of a trust account, or the
    bank's service charge. ``purpose`` is a state rule's words for what the
    money is kept there for. Flushes; the caller commits."""
    db.query(TrustAccount.id).filter_by(id=row.id).with_for_update().one()
    account = row.account
    if not account.is_active:
        raise BrokerageProblem(f"{account.name} is inactive. Make it active first.")
    amount = _q(amount)
    if kind == "fee":
        other = db.get(Account, other_account_id) if other_account_id else None
        if (
            other is None
            or other.account_type != AccountType.EXPENSE
            or not other.is_active
        ):
            raise BrokerageProblem(
                "Choose the expense account the bank's service charge is posted to."
            )
        words = f"Bank service charge, {account.name}"
    else:
        other = db.get(Account, other_account_id) if other_account_id else None
        # the owner's own pocket is an equity account
        if (
            other is None
            or other.account_type != AccountType.EQUITY
            or not other.is_active
        ):
            other = _operating(
                db,
                other_account_id,
                "Choose the operating bank account or the equity account the "
                "brokerage's money " + ("comes from." if kind == "in" else "goes to."),
            )
        words = f"The brokerage's own funds{purpose}, {account.name}"
    entry = TrustOwnEntry(
        account_id=account.id,
        kind=kind,
        date=on,
        amount=amount,
        other_account_id=other.id,
        reference=reference,
        memo=memo,
        voided=False,
    )
    if kind == "out":
        there = own_balance(db, account.id, on)
        if amount > there:
            raise BrokerageProblem(
                f"The brokerage has {usd(max(there, ZERO))} of its own in "
                f"{account.name} on {date_text(on)}, so {usd(amount)} can't be taken "
                "out. The rest is other people's money."
            )
        now = [e for e in own_entries(db, account.id) if not e.voided]
        day = _own_day_made_short(now, [*now, entry])
        if day is not None:
            raise BrokerageProblem(
                f"Taking out {usd(amount)} on {date_text(on)} would take the "
                f"brokerage's own funds below zero on {date_text(day)}, after the "
                "entries already made."
            )
    into, out_of = (account, other) if kind == "in" else (other, account)
    txn = create_journal_entry(
        db,
        on,
        words,
        [
            {
                "account_id": into.id,
                "debit": amount,
                "credit": ZERO,
                "description": words,
            },
            {
                "account_id": out_of.id,
                "debit": ZERO,
                "credit": amount,
                "description": words,
            },
        ],
        source_type=OWN_SOURCES[kind],
        source_id=row.id,
        reference=reference or "",
    )
    entry.transaction_id = txn.id
    db.add(entry)
    db.flush()
    return entry


def own_void_refusal(db: Session, entry: TrustOwnEntry) -> str:
    """Why an entry can't be voided now; "" when it can."""
    if entry.voided:
        return "This entry is already void."
    if entry.kind != "in":
        return ""
    now = [e for e in own_entries(db, entry.account_id) if not e.voided]
    day = _own_day_made_short(now, [e for e in now if e.id != entry.id])
    if day is not None:
        return (
            "This money has been used: without it the brokerage's own funds would "
            f"be below zero on {date_text(day)}. Void what used it first, or put "
            "the right amount in first."
        )
    return ""


def void_own(db: Session, entry: TrustOwnEntry) -> None:
    """Reverse an entry on the day it was posted. Flushes; the caller
    commits."""
    from app.services.bank_posting import void_document

    db.query(TrustAccount.id).filter_by(
        account_id=entry.account_id
    ).with_for_update().one()
    db.refresh(entry)
    why = own_void_refusal(db, entry)
    if why:
        raise BrokerageProblem(why)
    txn = db.get(Transaction, entry.transaction_id)
    entry.void_transaction_id = void_document(db, txn, f"{txn.source_type}_void").id
    entry.voided = True
    db.flush()
