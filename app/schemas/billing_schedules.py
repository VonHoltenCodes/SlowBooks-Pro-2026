"""Billing schedule (#1090): a customer's purchase order billed in milestones."""

from datetime import date as dt_date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import MAX_LINE_AMOUNT, StrictModel, WholeCents

# The status filter's choices, as the screen names them.
STATUS_LABELS = dict(
    pending="Pending", ready="Ready to invoice", invoiced="Invoiced", paid="Paid"
)

_HUNDRED = Decimal("100")


def _text(v, limit: int):
    """Trimmed text, blank as None, refused past its column."""
    if v is None:
        return None
    v = str(v).strip()
    if not v:
        return None
    if len(v) > limit:
        raise ValueError(f"must be {limit} characters or fewer")
    return v


class MilestoneIn(StrictModel):
    """A milestone as the schedule's form sends it. `id` names a milestone
    the schedule already has; one sent without an id is new, and one the
    schedule has that is not sent is removed."""

    id: Optional[int] = Field(None, ge=1)
    description: str
    percent: Optional[Decimal] = Field(
        None,
        description="The milestone as a share of the PO value (25 is 25%). "
        "Send this or amount, not both.",
    )
    amount: Optional[WholeCents("A milestone amount")] = Field(
        None, description="The milestone as a fixed amount. Send this or percent."
    )
    event: Optional[str] = Field(
        None,
        description="What the milestone waits on (Drawing approval, Delivery). "
        "It is marked complete by hand.",
    )
    due_date: Optional[dt_date] = Field(
        None,
        description="The date the milestone falls due, or the date its event "
        "is expected. A milestone with a date and no event is ready to "
        "invoice once the date arrives.",
    )
    is_taxable: Optional[bool] = Field(
        None,
        description="Whether the milestone's invoice line is taxable. The "
        "amount is before tax: a taxable milestone's invoice adds sales tax on "
        "top (none for a customer or job that is tax exempt). Left out, a new "
        "milestone is not taxable and one the schedule has keeps its setting.",
    )

    @field_validator("description")
    @classmethod
    def _description(cls, v):
        v = _text(v, 200)
        if v is None:
            raise ValueError("Give the milestone a description.")
        return v

    @field_validator("event")
    @classmethod
    def _event(cls, v):
        return _text(v, 200)

    @model_validator(mode="after")
    def _one_measure(self):
        if (self.percent is None) == (self.amount is None):
            raise ValueError(
                "A milestone is a percent of the PO value or a fixed amount: "
                "give one of the two."
            )
        if self.percent is not None:
            if self.percent <= 0 or self.percent > _HUNDRED:
                raise ValueError(
                    "A milestone's percent is more than 0 and no more than 100."
                )
            if self.percent != self.percent.quantize(Decimal("0.0001")):
                raise ValueError("A milestone's percent has at most four decimals.")
        elif self.amount <= 0:
            raise ValueError("A milestone's amount is more than zero.")
        elif self.amount > MAX_LINE_AMOUNT:
            raise ValueError(
                f"A milestone's amount must be {MAX_LINE_AMOUNT:,} or less."
            )
        return self


class _ScheduleFields(StrictModel):
    @field_validator("po_number", check_fields=False)
    @classmethod
    def _po_number(cls, v):
        return _text(v, 100)

    @field_validator("total_amount", check_fields=False)
    @classmethod
    def _total(cls, v):
        if v is None:
            return v
        if v <= 0:
            raise ValueError("The PO value is more than zero.")
        if v > MAX_LINE_AMOUNT:
            raise ValueError(f"The PO value must be {MAX_LINE_AMOUNT:,} or less.")
        return v


class BillingScheduleCreate(_ScheduleFields):
    job_id: int = Field(ge=1)
    po_number: Optional[str] = None
    po_date: Optional[dt_date] = None
    total_amount: WholeCents("The PO value")
    notes: Optional[str] = None
    milestones: List[MilestoneIn] = []


class BillingScheduleUpdate(_ScheduleFields):
    """Edit a billing schedule. A field left out is unchanged; `milestones`
    sent is the whole list (see MilestoneIn)."""

    po_number: Optional[str] = None
    po_date: Optional[dt_date] = None
    total_amount: Optional[WholeCents("The PO value")] = None
    notes: Optional[str] = None
    milestones: Optional[List[MilestoneIn]] = None


class CompleteIn(StrictModel):
    # The day the event happened; blank is today
    completed_on: Optional[dt_date] = None


class ReopenIn(StrictModel):
    """Reopen takes nothing: an unknown field is a 422."""


class MilestoneInvoiceIn(StrictModel):
    # The invoice date; blank is today
    date: Optional[dt_date] = None
    # As on any invoice (#256): an invoice that takes the customer past
    # their credit limit is made only when this says so.
    allow_over_credit_limit: bool = False


class MilestoneOut(BaseModel):
    id: int
    line_no: int
    description: str
    percent: Optional[float] = None
    amount: float
    event: Optional[str] = None
    due_date: Optional[dt_date] = None
    completed_on: Optional[dt_date] = None
    # the day it became ready to invoice: the day its event was marked
    # complete, or its date (no event) once that has come; None while waiting
    ready_on: Optional[dt_date] = None
    # its invoice line is taxable (the amount is before tax)
    is_taxable: bool = False
    # pending | ready | invoiced | paid
    status: str
    invoice_id: Optional[int] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[dt_date] = None
    invoice_total: Optional[float] = None
    invoice_balance_due: Optional[float] = None


class ChangeOrderRef(BaseModel):
    """An approved owner change order on the job, listed with the schedule
    for reference. It is billed on its own invoices and is in none of the
    schedule's figures."""

    id: int
    number: str
    title: Optional[str] = None
    description: Optional[str] = None
    approved_on: Optional[dt_date] = None
    amount: float


class BillingScheduleOut(BaseModel):
    id: int
    job_id: int
    job_name: Optional[str] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    po_number: Optional[str] = None
    po_date: Optional[dt_date] = None
    notes: Optional[str] = None
    # The PO value, what its milestones add up to and what no milestone covers
    total_amount: float
    scheduled: float = 0
    unscheduled: float = 0
    # Milestone amounts on an invoice, and the PO value not yet invoiced:
    # amounts before tax, as the PO value is
    invoiced: float = 0
    unbilled: float = 0
    # Milestones ready to invoice now
    ready: float = 0
    # On the milestones' invoices, sales tax included: received and still owed
    paid: float = 0
    unpaid: float = 0
    # complete once every milestone is on an invoice (voiding one reopens
    # it); open otherwise. Read, never stored.
    status: str = "open"
    milestones: List[MilestoneOut] = []
    # The job's approved owner change orders that move the contract: billed
    # on their own invoices, outside every figure above
    change_orders: List[ChangeOrderRef] = []
