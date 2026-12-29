from datetime import date as dt_date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.common import StrictId, StrictModel, WholeCents


class CreditRefundCreate(StrictModel):
    """Pay a customer's credit back to them (#1840): the unapplied part of a
    payment, or what is left of a credit memo."""

    date: dt_date
    # Left out: all of the credit that is left. Never more than that.
    amount: Optional[WholeCents("The refund amount")] = None
    # The bank or credit card account the money is paid from.
    account_id: StrictId
    # A check number, or how else the money went.
    reference: Optional[str] = Field(None, max_length=100)


class PaymentReturnCreate(StrictModel):
    """The bank returned a payment (#1841): a check with no money behind it,
    or a transfer sent back."""

    # The day the bank took the money back.
    date: dt_date
    # What the bank charged for it, and the expense account it goes to.
    bank_fee: Optional[WholeCents("The bank's fee")] = Field(None, ge=0)
    bank_fee_account_id: Optional[StrictId] = None
    # What the customer is charged for it: a new invoice dated the same day.
    # The income account; left out, the company's default one.
    customer_fee: Optional[WholeCents("The customer's fee")] = Field(None, ge=0)
    customer_fee_account_id: Optional[StrictId] = None
    # Only for a payment in a deposit that doesn't name its payments: the
    # bank account it went into. Any other payment's account is known.
    bank_account_id: Optional[StrictId] = None


class PaymentReturnOut(BaseModel):
    """A payment's return, while it stands. `id` is its entry in the ledger."""

    id: int
    date: dt_date
    amount: Decimal
    account_id: int
    account_name: str = ""
    bank_fee: Decimal = Decimal("0")
    fee_invoice_id: Optional[int] = None
    fee_invoice_number: Optional[str] = None

    model_config = {"from_attributes": True}


class CreditRefundOut(BaseModel):
    """A refund that stands. `id` is its entry in the ledger."""

    id: int
    date: dt_date
    amount: Decimal
    account_id: int
    account_name: str = ""
    reference: str = ""
    # Paid from a bank account, so it prints as a check
    printable: bool = False

    model_config = {"from_attributes": True}
