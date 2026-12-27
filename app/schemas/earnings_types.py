from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
)

from app.schemas.common import StrictModel, WholeCents, _blank_to_none

CalcMethod = Literal["hours_rate", "hours_multiplier", "flat", "typed"]

TypeName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)
]
Box14Label = Annotated[
    Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]],
    BeforeValidator(_blank_to_none),
]
# far under what the money columns hold, so a slip is refused in a sentence
# here rather than by the database
_MOST = Decimal("9999999.99")


def _multiplier(v):
    if v is None:
        return v
    if v <= 0 or v > 100:
        raise ValueError("The multiplier must be more than 0 and no more than 100.")
    if v != v.quantize(Decimal("0.0001")):
        raise ValueError("A multiplier is kept to four decimal places.")
    return v


def _hours(v):
    if v is None:
        return v
    if v < 0 or v > 1000:
        raise ValueError("Hours must be between 0 and 1,000.")
    if v != v.quantize(Decimal("0.01")):
        raise ValueError("Hours are kept to two decimal places.")
    return v


def _amount(v):
    if v is not None and (v < 0 or v > _MOST):
        raise ValueError("An earnings amount must be between $0.00 and $9,999,999.99.")
    return v


Multiplier = Annotated[Optional[Decimal], AfterValidator(_multiplier)]
Hours = Annotated[Optional[Decimal], AfterValidator(_hours)]
Amount = Annotated[Optional[WholeCents("An earnings amount")], AfterValidator(_amount)]


class EarningsTypeCreate(StrictModel):
    """A pay item: how it is figured, the taxes it is subject to, where it
    posts. `multiplier` is for hours_multiplier, `flat_amount` for flat."""

    name: TypeName
    calc_method: CalcMethod = "hours_rate"
    multiplier: Multiplier = None
    flat_amount: Amount = None
    subject_federal: bool = True
    subject_state: bool = True
    subject_local: bool = True
    subject_ss: bool = True
    subject_medicare: bool = True
    subject_futa: bool = True
    subject_suta: bool = True
    counts_overtime: bool = False
    expense_account_id: Optional[int] = Field(
        default=None,
        description="An expense or cost of goods sold account; null posts to "
        "the gross wages account the pay run uses.",
    )
    w2_box14_label: Box14Label = None
    non_cash: bool = Field(
        default=False,
        description="Not paid in cash: the amount is added to the wages of the "
        "taxes switched on, not to gross or net pay, and posts nothing. For a "
        "flat or typed amount only.",
    )
    shareholders_only: bool = Field(
        default=False,
        description="Only for an employee marked as a more than 2% S "
        "corporation shareholder (scorp_shareholder).",
    )


class EarningsTypeUpdate(StrictModel):
    name: Optional[TypeName] = None
    calc_method: Optional[CalcMethod] = None
    multiplier: Multiplier = None
    flat_amount: Amount = None
    subject_federal: Optional[bool] = None
    subject_state: Optional[bool] = None
    subject_local: Optional[bool] = None
    subject_ss: Optional[bool] = None
    subject_medicare: Optional[bool] = None
    subject_futa: Optional[bool] = None
    subject_suta: Optional[bool] = None
    counts_overtime: Optional[bool] = None
    expense_account_id: Optional[int] = None
    w2_box14_label: Box14Label = None
    non_cash: Optional[bool] = None
    shareholders_only: Optional[bool] = None
    is_active: Optional[bool] = None


class EarningsTypeResponse(BaseModel):
    id: int
    name: str
    calc_method: str
    multiplier: Optional[float] = None
    flat_amount: Optional[float] = None
    subject_federal: bool
    subject_state: bool
    subject_local: bool
    subject_ss: bool
    subject_medicare: bool
    subject_futa: bool
    subject_suta: bool
    counts_overtime: bool
    expense_account_id: Optional[int] = None
    w2_box14_label: Optional[str] = None
    non_cash: bool = False
    shareholders_only: bool = False
    is_active: bool
    # a pay stub (a draft's or a void one's included) has a line of it: it
    # is made inactive, not deleted
    used: bool = False
    model_config = {"from_attributes": True}


class EarningsLineInput(StrictModel):
    """One earnings line for an employee on a pay run: `hours` for a type
    figured by the hour, `amount` for a typed one, neither for a flat one."""

    earnings_type_id: int
    hours: Hours = None
    amount: Amount = None


class PayStubEarningResponse(BaseModel):
    """An earnings line as the stub was figured (#1690)."""

    earnings_type_id: int
    name: str
    calc_method: str
    hours: Optional[float] = None
    rate: Optional[float] = None
    multiplier: Optional[float] = None
    amount: float = 0
    subject_federal: bool = True
    subject_state: bool = True
    subject_local: bool = True
    subject_ss: bool = True
    subject_medicare: bool = True
    subject_futa: bool = True
    subject_suta: bool = True
    counts_overtime: bool = False
    expense_account_id: Optional[int] = None
    w2_box14_label: Optional[str] = None
    # not paid in cash (#1729): in taxable wages, not in gross_pay
    non_cash: bool = False
    model_config = {"from_attributes": True}
