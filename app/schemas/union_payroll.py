"""Union payroll, piece 1 (#1654): locals, classifications, funds and the
dated rate sheets. Every refusal is a sentence the user reads."""

from datetime import date as dt_date
from datetime import time as dt_time
from decimal import Decimal
from typing import Annotated, Any, Optional

from pydantic import BaseModel, BeforeValidator, field_validator, model_validator

from app.models.union_payroll import (
    BURDEN_ROUTINGS,
    CLASSIFICATION_KINDS,
    EXTRA_KINDS,
    FUND_BASES,
    FUND_PAID_BY,
    LOCAL_KINDS,
    WAGE_METHODS,
)
from app.schemas.common import StrictModel


def _words(values) -> str:
    values = list(values)
    return ", ".join(values[:-1]) + " or " + values[-1]


def _one_of(value, allowed, label):
    if value is not None and value not in allowed:
        raise ValueError(f"{label} must be {_words(allowed)}.")
    return value


def _decimal(label: str, places: int, low: Decimal, high: Decimal):
    """A number from `low` to `high` with at most `places` decimals."""

    def check(value):
        if value is None:
            return value
        if isinstance(value, bool):
            raise ValueError(f"{label} takes a number.")
        try:
            n = value if isinstance(value, Decimal) else Decimal(str(value).strip())
        except (ArithmeticError, ValueError, TypeError):
            raise ValueError(f"{label} takes a number.") from None
        if not n.is_finite():
            raise ValueError(f"{label} takes a number.")
        if n < low or n > high:
            raise ValueError(f"{label} must be from {low} to {high}.")
        if n != n.quantize(Decimal(1).scaleb(-places)):
            raise ValueError(f"{label} takes at most {places} decimal places.")
        return n

    return check


def Num(label: str, places: int = 4, low="0", high="99999"):
    return Annotated[
        Decimal, BeforeValidator(_decimal(label, places, Decimal(low), Decimal(high)))
    ]


def _name(value, label):
    if value is None:
        return value
    value = str(value).strip()
    if not value:
        raise ValueError(f"{label} can't be blank.")
    return value


# --- Locals ----------------------------------------------------------------
class _LocalChecks(StrictModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _n(cls, v):
        return _name(v, "A local's name")

    @field_validator("kind", check_fields=False)
    @classmethod
    def _kind(cls, v):
        return _one_of(v, LOCAL_KINDS, "A local's kind")


class UnionLocalCreate(_LocalChecks):
    name: str
    union_name: Optional[str] = None
    local_number: Optional[str] = None
    trade: Optional[str] = None
    notes: Optional[str] = None
    association_member: bool = False
    # union, or prevailing_wage: a wage determination (piece 5)
    kind: str = "union"


class UnionLocalUpdate(_LocalChecks):
    name: Optional[str] = None
    union_name: Optional[str] = None
    local_number: Optional[str] = None
    trade: Optional[str] = None
    notes: Optional[str] = None
    association_member: Optional[bool] = None
    is_active: Optional[bool] = None
    kind: Optional[str] = None


# --- Classifications -------------------------------------------------------
class _ClassChecks(StrictModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _n(cls, v):
        return _name(v, "A classification's name")

    @field_validator("kind", check_fields=False)
    @classmethod
    def _k(cls, v):
        return _one_of(v, CLASSIFICATION_KINDS, "A classification's kind")


class UnionClassificationCreate(_ClassChecks):
    name: str
    kind: str = "journeyman"
    sort_order: int = 100


class UnionClassificationUpdate(_ClassChecks):
    name: Optional[str] = None
    kind: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class UnionClassificationResponse(BaseModel):
    id: int
    local_id: int
    name: str
    kind: str
    sort_order: int
    is_active: bool
    model_config = {"from_attributes": True}


# --- Funds -----------------------------------------------------------------
class _FundChecks(StrictModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _n(cls, v):
        return _name(v, "A fund's name")

    @field_validator("paid_by", check_fields=False)
    @classmethod
    def _p(cls, v):
        return _one_of(v, FUND_PAID_BY, "Who pays a fund")

    @field_validator("basis", check_fields=False)
    @classmethod
    def _b(cls, v):
        return _one_of(v, FUND_BASES, "What a fund is charged on")

    @field_validator("burden_routing", check_fields=False)
    @classmethod
    def _r(cls, v):
        return _one_of(v, BURDEN_ROUTINGS, "A fund's routing")


class UnionFundCreate(_FundChecks):
    name: str
    paid_by: str = "employer"
    basis: str = "hours_worked"
    percent_includes_foreman_premium: bool = True
    percent_includes_vacation: bool = True
    vendor_id: Optional[int] = None
    expense_account_id: Optional[int] = None
    liability_account_id: Optional[int] = None
    burden_routing: str = "fringe_pool"
    association_only: bool = False
    # each member chooses to have it or not (member-paid funds only)
    member_chooses: bool = False
    sort_order: int = 100


class UnionFundUpdate(_FundChecks):
    name: Optional[str] = None
    paid_by: Optional[str] = None
    basis: Optional[str] = None
    percent_includes_foreman_premium: Optional[bool] = None
    percent_includes_vacation: Optional[bool] = None
    vendor_id: Optional[int] = None
    expense_account_id: Optional[int] = None
    liability_account_id: Optional[int] = None
    burden_routing: Optional[str] = None
    association_only: Optional[bool] = None
    member_chooses: Optional[bool] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class UnionFundResponse(BaseModel):
    id: int
    local_id: int
    name: str
    paid_by: str
    basis: str
    percent_includes_foreman_premium: bool
    percent_includes_vacation: bool
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    expense_account_id: Optional[int] = None
    liability_account_id: Optional[int] = None
    burden_routing: str
    association_only: bool
    member_chooses: bool = False
    sort_order: int
    is_active: bool
    model_config = {"from_attributes": True}


# --- Sheets ----------------------------------------------------------------
class _SheetChecks(StrictModel):
    @field_validator("label", check_fields=False)
    @classmethod
    def _l(cls, v):
        return _name(v, "A sheet's label")


class UnionSheetCreate(_SheetChecks):
    label: str
    effective_from: dt_date
    effective_from_time: Optional[dt_time] = None
    effective_to: Optional[dt_date] = None
    counties: Optional[str] = None
    notes: Optional[str] = None
    options: Optional[dict[str, Any]] = None


class UnionSheetUpdate(_SheetChecks):
    label: Optional[str] = None
    effective_from: Optional[dt_date] = None
    effective_from_time: Optional[dt_time] = None
    effective_to: Optional[dt_date] = None
    counties: Optional[str] = None
    notes: Optional[str] = None
    options: Optional[dict[str, Any]] = None


class CopyForwardIn(_SheetChecks):
    effective_from: dt_date
    effective_from_time: Optional[dt_time] = None
    label: Optional[str] = None


class WageRowIn(StrictModel):
    classification_id: int
    method: str = "amount"
    # dollars (amount, dollars_over) or percent (percent_of)
    value: Num("A wage", 4, "-9999", "99999")
    base_classification_id: Optional[int] = None
    second_wage: Optional[Num("A second wage", 4)] = None
    advance_after_hours: Optional[Num("Hours to the next step", 2, "0.01")] = None
    advance_to_classification_id: Optional[int] = None

    @field_validator("method")
    @classmethod
    def _m(cls, v):
        return _one_of(v, WAGE_METHODS, "A wage's method")

    @model_validator(mode="after")
    def _ranges(self):
        if self.method == "amount" and self.value < 0:
            raise ValueError("A wage can't be negative.")
        if self.method == "amount" and self.value != self.value.quantize(
            Decimal("0.01")
        ):
            raise ValueError("A wage amount is in whole cents.")
        if self.method == "percent_of" and not (0 < self.value <= 200):
            raise ValueError(
                "A wage that is a percent of another is more than 0 and at most 200."
            )
        return self


class FundCellIn(StrictModel):
    fund_id: int
    # None = the fund's default for every classification on the sheet
    classification_id: Optional[int] = None
    rate: Num("A fund rate", 4) = Decimal(0)
    flat_amount: Optional[Num("A fund's flat part", 4)] = None
    at_overtime_multiplier: bool = False


class SheetGridIn(StrictModel):
    wages: list[WageRowIn] = []
    cells: list[FundCellIn] = []


class SheetExtraIn(StrictModel):
    # the extra's id when it is one already on the sheet: changed in place,
    # so the time entries that chose it keep it
    id: Optional[int] = None
    name: str
    kind: str = "premium_per_hour"
    amount: Num("An extra's amount", 4)
    taxable: bool = True

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return _name(v, "An extra's name")

    @field_validator("kind")
    @classmethod
    def _k(cls, v):
        return _one_of(v, EXTRA_KINDS, "An extra's kind")


class WageRowResponse(BaseModel):
    classification_id: int
    method: str
    value: float
    base_classification_id: Optional[int] = None
    second_wage: Optional[float] = None
    advance_after_hours: Optional[float] = None
    advance_to_classification_id: Optional[int] = None
    model_config = {"from_attributes": True}


class FundCellResponse(BaseModel):
    fund_id: int
    classification_id: Optional[int] = None
    rate: float
    flat_amount: Optional[float] = None
    at_overtime_multiplier: bool
    model_config = {"from_attributes": True}


class SheetExtraResponse(BaseModel):
    id: int
    name: str
    kind: str
    amount: float
    taxable: bool
    sort_order: int
    model_config = {"from_attributes": True}


class ResolvedWage(BaseModel):
    classification_id: int
    wage: float
    second_wage: Optional[float] = None


class UnionSheetSummary(BaseModel):
    id: int
    local_id: int
    label: str
    effective_from: dt_date
    effective_from_time: Optional[dt_time] = None
    effective_to: Optional[dt_date] = None
    counties: Optional[str] = None
    model_config = {"from_attributes": True}


class UnionSheetResponse(UnionSheetSummary):
    notes: Optional[str] = None
    options: dict[str, Any] = {}
    wages: list[WageRowResponse] = []
    cells: list[FundCellResponse] = []
    extras: list[SheetExtraResponse] = []
    resolved: list[ResolvedWage] = []
    # a sentence when the wages cannot be worked out (a loop entered before
    # a check existed, a base left without a wage)
    resolve_problem: Optional[str] = None


class UnionLocalResponse(BaseModel):
    id: int
    name: str
    union_name: Optional[str] = None
    local_number: Optional[str] = None
    trade: Optional[str] = None
    notes: Optional[str] = None
    association_member: bool
    is_active: bool
    kind: str = "union"
    member_count: int = 0
    sheet_count: int = 0
    model_config = {"from_attributes": True}


class UnionLocalDetail(UnionLocalResponse):
    classifications: list[UnionClassificationResponse] = []
    funds: list[UnionFundResponse] = []
    sheets: list[UnionSheetSummary] = []
