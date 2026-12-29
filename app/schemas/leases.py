"""Leases and the rent roll: a landlord's tenants, what each pays and for how
long (app/services/leases.py)."""

from datetime import date as dt_date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.leases import LEASE_TYPES
from app.schemas.common import StrictModel, WholeCents, choice_error
from app.services.leases import STATUS_LABELS, TYPE_LABELS

_MAX_MONEY = Decimal("9999999999999.99")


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


def _not_negative(v, label: str):
    if v is not None and (v < 0 or v > _MAX_MONEY):
        raise ValueError(f"{label} can't be negative or past $9,999,999,999,999.99.")
    return v


class RentStepIn(StrictModel):
    effective_date: dt_date = Field(
        description="The day the new rent starts. After the lease start."
    )
    monthly_rent: WholeCents("A rent step") = Field(
        description="The base rent a month from that day."
    )

    @field_validator("monthly_rent")
    @classmethod
    def _rent(cls, v):
        return _not_negative(v, "A rent step")


class _LeaseFields(StrictModel):
    unit: Optional[str] = Field(None, description='The unit or suite ("Bay 2").')
    square_feet: Optional[Decimal] = Field(None, ge=0, le=Decimal("9999999999.99"))
    lease_type: Optional[str] = Field(
        None,
        description="gross, modified_gross or nnn (triple net: the tenant pays "
        "its share of taxes, insurance and maintenance as recoveries).",
    )
    end_date: Optional[dt_date] = Field(
        None,
        description="The last day of the term. Left out: month to month. A "
        "date past with no move-out date is a tenant holding over, billed "
        "month to month until one is entered.",
    )
    monthly_recoveries: Optional[WholeCents("Monthly recoveries")] = Field(
        None,
        description="Billed each month on account of the tenant's share of the "
        "building's costs (CAM, real estate taxes, insurance).",
    )
    security_deposit: Optional[WholeCents("The security deposit")] = Field(
        None, description="The deposit held, as the lease states it."
    )
    rent_item_id: Optional[int] = Field(
        None, ge=1, description="The item the monthly bill's rent line uses."
    )
    recoveries_item_id: Optional[int] = Field(
        None, ge=1, description="The item the recoveries line uses."
    )
    move_out_date: Optional[dt_date] = Field(
        None,
        description="The day the tenant left: off the rent roll from then, and "
        "the one thing that ends its billing.",
    )
    prorate: Optional[bool] = Field(
        None,
        description="Bill a part-month by the day: the days the tenant has the "
        "space over the days in that month (the default). False: every month "
        "the lease touches is owed whole, and a rent step inside a month "
        "starts with the next bill.",
    )
    notes: Optional[str] = None
    steps: Optional[List[RentStepIn]] = Field(
        None,
        description="The scheduled rent changes. Sent, they replace the "
        "lease's steps; left out, the steps stay.",
    )

    @field_validator("unit")
    @classmethod
    def _unit(cls, v):
        return _text(v, 100)

    @field_validator("notes")
    @classmethod
    def _notes(cls, v):
        return _text(v, 4000)

    @field_validator("lease_type")
    @classmethod
    def _type(cls, v):
        if v is None:
            return v
        if v not in LEASE_TYPES:
            raise choice_error("Lease type", TYPE_LABELS, "lease_type")
        return v

    @field_validator("monthly_recoveries", "security_deposit")
    @classmethod
    def _money(cls, v, info):
        return _not_negative(v, info.field_name.replace("_", " ").capitalize())


class LeaseCreate(_LeaseFields):
    customer_id: int = Field(
        ge=1, description="The tenant: a customer, usually under the property."
    )
    start_date: dt_date
    monthly_rent: WholeCents("The monthly rent") = Field(
        description="The base rent a month from the start date."
    )

    @field_validator("monthly_rent")
    @classmethod
    def _rent(cls, v):
        return _not_negative(v, "The monthly rent")


class LeaseUpdate(_LeaseFields):
    """Only the fields sent change. Send end_date or move_out_date as null to
    clear it."""

    customer_id: Optional[int] = Field(None, ge=1)
    start_date: Optional[dt_date] = None
    monthly_rent: Optional[WholeCents("The monthly rent")] = None

    @field_validator("monthly_rent")
    @classmethod
    def _rent(cls, v):
        return _not_negative(v, "The monthly rent")


class BillingIn(StrictModel):
    first_due: Optional[dt_date] = Field(
        None,
        description="The first bill's date, not before the lease start. It "
        "bills the month it is in; every bill after it is dated the first. Left "
        "out: the lease start, or for a tenant already in the coming first of "
        "the month. Ignored when the lease is already billed (its schedule is "
        "brought in step instead).",
    )
    terms: Optional[str] = Field(None, description='Default "Due on receipt".')


class BillingPreviewIn(StrictModel):
    """The parts of a lease its bills are worked out from."""

    start_date: dt_date
    end_date: Optional[dt_date] = None
    move_out_date: Optional[dt_date] = None
    monthly_rent: WholeCents("The monthly rent")
    monthly_recoveries: Optional[WholeCents("Monthly recoveries")] = None
    prorate: bool = True
    steps: List[RentStepIn] = []

    @field_validator("monthly_rent", "monthly_recoveries")
    @classmethod
    def _money(cls, v, info):
        return _not_negative(v, info.field_name.replace("_", " ").capitalize())


class BillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: dt_date
    first_day: dt_date = Field(description="The first day it covers.")
    last_day: dt_date
    days: int
    month_days: int = Field(description="The days in that month.")
    part_month: bool
    rent: Decimal
    recoveries: Decimal
    total: Decimal


class BillingPreviewOut(BaseModel):
    first: BillOut
    last: Optional[BillOut] = Field(
        None, description="None for a lease with no end date and no move-out date."
    )


class RentStepOut(BaseModel):
    effective_date: dt_date
    monthly_rent: Decimal


class LeaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    tenant_name: Optional[str] = None
    property_id: Optional[int] = None
    property_name: Optional[str] = None
    unit: Optional[str] = None
    square_feet: Optional[Decimal] = None
    lease_type: str
    lease_type_label: str
    start_date: dt_date
    end_date: Optional[dt_date] = None
    move_out_date: Optional[dt_date] = None
    status: str = Field(description=", ".join(STATUS_LABELS))
    status_label: str
    monthly_rent: Decimal = Field(description="The starting rent.")
    current_rent: Decimal = Field(description="The rent in effect on the date asked.")
    annual_rent: Decimal
    annual_rent_per_sf: Optional[Decimal] = None
    monthly_recoveries: Decimal
    security_deposit: Decimal
    next_step_date: Optional[dt_date] = None
    next_step_rent: Optional[Decimal] = None
    months_remaining: Optional[Decimal] = None
    balance: Optional[Decimal] = Field(
        None,
        description="What was owed on the date asked: all the tenant owes, or "
        "for a tenant with several leases what is open on this lease's own "
        "invoices.",
    )
    tenant_balance: Optional[Decimal] = Field(
        None, description="All the tenant owed on the date asked."
    )
    prorate: bool = True
    billed_through: Optional[dt_date] = Field(
        None, description="The last day its bills have covered."
    )
    rent_item_id: Optional[int] = None
    recoveries_item_id: Optional[int] = None
    recurring_invoice_id: Optional[int] = None
    billing_state: str = Field(
        "none",
        description="none (not set up), active, waiting (billing_problem says "
        "for what), paused, or ended (the move-out date).",
    )
    billing_state_label: str = "Not billed"
    billing_active: bool = False
    billing_next_due: Optional[dt_date] = None
    billing_problem: Optional[str] = Field(
        None, description="Why the next bill can't be made until the lease is fixed."
    )
    unbilled: Optional[str] = Field(
        None, description="Days no bill covers, after a pause; None when all are."
    )
    billing_notes: List[str] = Field(
        [],
        description="On the answer to a save: what it means for the lease's "
        "billing, to tell the person.",
    )
    notes: Optional[str] = None
    steps: List[RentStepOut] = []


class RentRollTotals(BaseModel):
    square_feet: Decimal
    current_rent: Decimal
    annual_rent: Decimal
    annual_rent_per_sf: Optional[Decimal] = Field(
        None, description="Over the leases with square feet entered, only."
    )
    monthly_recoveries: Decimal
    security_deposit: Decimal
    balance: Decimal = Field(
        description="What the tenants listed owe, each counted once."
    )
    other_balance: Decimal = Field(
        description="The part of it on none of the leases listed: other "
        "invoices, and payments not applied, of tenants with several leases."
    )
    leases_in_place: int
    leases_upcoming: int
    month_to_month: int
    holding_over: int = Field(
        description="How many of those are past the end of their term."
    )
    walt_years: Optional[Decimal] = Field(
        None,
        description="Weighted average lease term remaining, in years, weighted "
        "by annual rent, over the in-place leases with a term.",
    )


class RentRollProperty(BaseModel):
    property_id: Optional[int] = None
    property_name: str
    leases: List[LeaseOut]
    totals: RentRollTotals


class RentRollOut(BaseModel):
    as_of: dt_date
    expiring_within_days: Optional[int] = None
    properties: List[RentRollProperty]
    totals: RentRollTotals
