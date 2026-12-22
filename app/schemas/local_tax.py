"""Local tax jurisdictions and their dated rates (#1691). Every refusal is a
sentence the user reads."""

import re
from datetime import date as dt_date
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, Field, field_validator

from app.schemas.common import StrictModel, WholeCents
from app.schemas.union_payroll import Num

# A rate in percent, 1.25 for 1.25%. No municipality is near 20%: a rate
# typed as 125 is refused.
ResidentRate = Num("The resident rate (percent)", 4, high="20")
NonresidentRate = Num("The nonresident rate (percent)", 4, high="20")


def _year_amount(v: Decimal) -> Decimal:
    if v is not None and not (0 <= v <= 9999):
        raise ValueError("The Local Services Tax for a year must be 0 or more.")
    return v


LstAnnual = Annotated[
    WholeCents("The Local Services Tax for a year"), AfterValidator(_year_amount)
]


def _exempt_under(v: Decimal) -> Decimal:
    if v is not None and not (0 <= v <= 999999):
        raise ValueError("The low-income exemption amount must be 0 or more.")
    return v


# the year's pay under which a low-income certificate exempts an employee
LstExemptUnder = Annotated[
    WholeCents("The low-income exemption amount"), AfterValidator(_exempt_under)
]


def psd_problem(state: str, code: Optional[str]) -> str:
    """Pennsylvania's codes are six digits: the tax collection district, the
    school district and the municipality, two digits each."""
    if state == "PA" and not re.fullmatch(r"[0-9]{6}", code or ""):
        return (
            "A Pennsylvania jurisdiction needs its six-digit PSD code, like "
            "123456: look it up on the state's Municipal Statistics site."
        )
    return ""


class LocalTaxRateIn(StrictModel):
    effective_date: dt_date
    resident_rate: ResidentRate = Decimal("0")
    nonresident_rate: NonresidentRate = Decimal("0")
    lst_annual: LstAnnual = Decimal("0")
    # blank: Pennsylvania's $12,000
    lst_exempt_under: Optional[LstExemptUnder] = None


class LocalTaxRateUpdate(StrictModel):
    effective_date: Optional[dt_date] = None
    resident_rate: Optional[ResidentRate] = None
    nonresident_rate: Optional[NonresidentRate] = None
    lst_annual: Optional[LstAnnual] = None
    lst_exempt_under: Optional[LstExemptUnder] = None


class _Names(StrictModel):
    @field_validator(
        "name", "state", "code", "w2_locality", "notes", check_fields=False
    )
    @classmethod
    def _tidy(cls, v, info):
        if v is None:
            return v
        v = v.strip()
        if info.field_name == "state":
            return v.upper()
        if info.field_name == "name" and not v:
            raise ValueError("Enter the jurisdiction's name.")
        return v or None


class LocalTaxJurisdictionCreate(_Names):
    name: str = Field(max_length=120)
    state: str = Field(max_length=2)
    code: Optional[str] = Field(default=None, max_length=20)
    collector_vendor_id: Optional[int] = None
    # where another office collects the Local Services Tax; blank: the same
    lst_collector_vendor_id: Optional[int] = None
    # blank: the company's Local Income Tax Payable account
    liability_account_id: Optional[int] = None
    # W-2 Box 20 when it is not the code (Pennsylvania) or the name
    w2_locality: Optional[str] = Field(default=None, max_length=20)
    notes: Optional[str] = Field(default=None, max_length=2000)
    is_active: bool = True
    # the first rates
    rate: LocalTaxRateIn


class LocalTaxJurisdictionUpdate(_Names):
    name: Optional[str] = Field(default=None, max_length=120)
    state: Optional[str] = Field(default=None, max_length=2)
    code: Optional[str] = Field(default=None, max_length=20)
    collector_vendor_id: Optional[int] = None
    lst_collector_vendor_id: Optional[int] = None
    liability_account_id: Optional[int] = None
    w2_locality: Optional[str] = Field(default=None, max_length=20)
    notes: Optional[str] = Field(default=None, max_length=2000)
    is_active: Optional[bool] = None


class LocalTaxRateResponse(BaseModel):
    id: int
    effective_date: dt_date
    resident_rate: float
    nonresident_rate: float
    lst_annual: float
    lst_exempt_under: Optional[float] = None
    model_config = {"from_attributes": True}


class LocalTaxJurisdictionResponse(BaseModel):
    id: int
    name: str
    state: str
    code: Optional[str] = None
    collector_vendor_id: Optional[int] = None
    collector_name: Optional[str] = None
    lst_collector_vendor_id: Optional[int] = None
    lst_collector_name: Optional[str] = None
    liability_account_id: Optional[int] = None
    w2_locality: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    # the rates in force today (null when none is yet), and all of them,
    # newest first
    current: Optional[LocalTaxRateResponse] = None
    rates: list[LocalTaxRateResponse] = []
    # how many employees live or work there, and whether it can be deleted
    # (never once an employee or a pay stub has used it), with the reason
    employee_count: int = 0
    can_delete: bool = False
    cannot_delete_reason: str = ""


class LocalTaxBillIn(StrictModel):
    """The collector to bill and the pay dates: a year and quarter, or a
    start and an end."""

    vendor_id: int
    year: Optional[int] = Field(default=None, ge=1900, le=9999)
    quarter: Optional[int] = Field(default=None, ge=1, le=4)
    start: Optional[dt_date] = None
    end: Optional[dt_date] = None
    bill_date: Optional[dt_date] = None
