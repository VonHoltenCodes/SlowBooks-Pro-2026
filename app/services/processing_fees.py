"""The fee a card processor kept out of money that reached the bank (#1689).

A processor used outside SlowBooks Pro pays out an invoice's money less its
fee: the invoice says $100 and the bank line says $97. Two places take the
fee: Receive payment on a To review line, where one payment came in net, and
Make Deposits, where a day's payments settled as one net deposit. Both book
it to the account the online providers' fees go to (Merchant Account Fees,
#583) unless another expense account is chosen.

On a payment the fee is one more line of the payment's own journal entry:
DR the bank for what arrived, DR the fee account for the fee, CR Accounts
Receivable for the whole. The payment's amount is the whole, so its invoices
read paid in full, and the line itself is the record of the fee
(`payment_fee` reads it back by its memo, as a provider's fee is found by
its own). The void reverses the entry line by line, the fee with it. Voiding
such a payment never leaves the fee standing, unlike an online provider's:
that choice belongs to a payment taken through SlowBooks Pro.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal
from typing import NamedTuple, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.services.accounting import _q
from app.services.payments.clearing import (
    default_fee_account_id,
    is_valid_fee_account,
)

ZERO = Decimal("0")

# how the fee's line on a payment's entry begins; the payer's name follows
FEE_LINE_LEAD = "Processing fee on payment from "


class Fee(NamedTuple):
    """A fee, resolved: how much, and the expense account it goes to."""

    amount: Decimal
    account_id: int


def fee_account(
    db: Session,
    account_id: Optional[int],
    where: str = "Processing fee",
    keep_id: Optional[int] = None,
) -> Account:
    """The expense account a fee goes to: the one named, else Merchant
    Account Fees, found or made as #583 does. Refused in a sentence when it
    is not an expense account or is inactive; `keep_id` is the account the
    record being edited has, which may since have been made inactive."""
    chosen = bool(account_id)
    acct = db.get(Account, account_id or default_fee_account_id(db))
    if acct is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{where}: the account it names is not in the chart of accounts. "
                "Nothing was saved."
            ),
        )
    if is_valid_fee_account(acct) or acct.id == keep_id:
        return acct
    if acct.is_active is False:
        problem = f"{acct.name} is inactive in the chart of accounts."
    else:
        problem = f"{acct.name} is not an expense account."
    raise HTTPException(
        status_code=400,
        detail=(
            f"{where}: {problem} Choose "
            f"{'another' if chosen else 'an'} expense account for the fee. "
            "Nothing was saved."
        ),
    )


# --- a fee on a customer payment ---------------------------------------------

_taking: ContextVar[Optional[Fee]] = ContextVar("payment_processing_fee", default=None)


@contextmanager
def taking_fee(fee: Optional[Fee]):
    """While open, the customer payment being created is received net of
    `fee`. create_payment is a route, whose parameters are its request, so
    its two callers with a fee (the bank feed, and an edit keeping the
    payment's own) hand it over here."""
    token = _taking.set(fee)
    try:
        yield
    finally:
        _taking.reset(token)


def current_fee() -> Optional[Fee]:
    return _taking.get()


def refuse_unusable(db: Session, fee: Fee, amount: Decimal, deposit_id: int) -> None:
    """A payment with a fee must leave something for the bank, and must go
    to a bank account or Undeposited Funds: applying a retainer moves no
    money, so no processor kept any of it."""
    if fee.amount >= amount:
        raise HTTPException(
            status_code=400,
            detail=(
                f"The ${fee.amount:,.2f} processing fee is as much as or more "
                f"than the ${amount:,.2f} payment, so nothing would reach the "
                "bank. Nothing was saved."
            ),
        )
    from app.services.undeposited_funds import uf_account_id

    acct = db.get(Account, deposit_id)
    if acct is not None and acct.bank_kind != "bank" and acct.id != uf_account_id(db):
        raise HTTPException(
            status_code=400,
            detail=(
                f"This payment has a ${fee.amount:,.2f} processing fee, so it "
                f"goes to a bank account or Undeposited Funds, not {acct.name}. "
                "Nothing was saved."
            ),
        )


def with_fee(lines: list[dict], fee: Fee, payer: str, class_id) -> list[dict]:
    """A payment's journal lines with the fee taken out of the first one,
    the money received, and put on a line of its own after it."""
    received, rest = lines[0], lines[1:]
    return [
        {**received, "debit": received["debit"] - fee.amount},
        {
            "account_id": fee.account_id,
            "debit": fee.amount,
            "credit": ZERO,
            "description": f"{FEE_LINE_LEAD}{payer}",
            "class_id": class_id,
        },
        *rest,
    ]


def payment_fee(payment) -> Optional[Fee]:
    """The fee on a posted payment, or None. A void payment still says the
    fee it had."""
    txn = payment.transaction
    if txn is None or txn.source_type != "payment":
        return None
    for ln in txn.lines:
        if ln.debit > 0 and (ln.description or "").startswith(FEE_LINE_LEAD):
            return Fee(_q(ln.debit), ln.account_id)
    return None
