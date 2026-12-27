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
