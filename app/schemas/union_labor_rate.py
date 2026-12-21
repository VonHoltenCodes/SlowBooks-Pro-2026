"""Union payroll, piece 4 (#1654): the burden setups the labor rate sheet
for change orders is figured with. Every refusal is a sentence the user
reads."""

from typing import Optional

from pydantic import Field, field_validator

from app.models.union_payroll import LABOR_GL_BASES, LABOR_PROFIT_BASES
from app.schemas.common import StrictModel
from app.schemas.union_payroll import Num, _name, _one_of

ADDED_KINDS = ("per_hour", "percent")
ADDED_BASES = ("base_wage", "wages_fringes", "subtotal")


class WcOverrideIn(StrictModel):
    """Workers' compensation for one classification: its own percent and
    class code."""

    classification_id: int
    percent: Num("A workers' compensation percent", 4, "0", "100")
    code: Optional[str] = Field(default=None, max_length=20)


class AddedLineIn(StrictModel):
    """A line the contractor adds: dollars per hour, or a percent of the
    base wage, the wages plus fringes or the subtotal so far; scaled by the
    overtime multiplier or the same in every column."""

    name: str = Field(max_length=120)
    kind: str = "per_hour"
    amount: Num("An added line's amount", 4, "0", "10000")
    base: str = "base_wage"
    scales: bool = False

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return _name(v, "An added line's name")

    @field_validator("kind")
    @classmethod
    def _k(cls, v):
        return _one_of(v, ADDED_KINDS, "An added line")

    @field_validator("base")
    @classmethod
    def _b(cls, v):
        return _one_of(v, ADDED_BASES, "An added line's base")


def _pct(label):
    return Num(label, 4, "0", "100")


class _SetupChecks(StrictModel):
    @field_validator("name", check_fields=False)
    @classmethod
    def _n(cls, v):
        return _name(v, "A setup's name")

    @field_validator("gl_base", check_fields=False)
    @classmethod
    def _g(cls, v):
        return _one_of(v, LABOR_GL_BASES, "The liability insurance base")

    @field_validator("profit_base", check_fields=False)
    @classmethod
    def _p(cls, v):
        return _one_of(v, LABOR_PROFIT_BASES, "The profit base")


class LaborRateSetupIn(_SetupChecks):
    """A whole setup. A percent left out is zero, except the payroll taxes,
    which start from the figures SlowBooks Pro already has (GET
    /api/union/labor-rate/starting-figures) when left out."""

    name: str = Field(max_length=120)
    is_default: bool = False
    prepared_for: Optional[str] = Field(default=None, max_length=200)
    ss_percent: Optional[_pct("Social Security")] = None
    medicare_percent: Optional[_pct("Medicare")] = None
    futa_percent: Optional[_pct("Federal unemployment")] = None
    suta_percent: Optional[_pct("State unemployment")] = None
    wc_percent: _pct("Workers' compensation") = 0
    wc_include_overtime_premium: bool = False
    wc_overrides: list[WcOverrideIn] = Field(default_factory=list, max_length=200)
    gl_percent: _pct("General liability insurance") = 0
    gl_base: str = "wages"
    extra_lines: list[AddedLineIn] = Field(default_factory=list, max_length=30)
    overhead_percent: Num("Overhead", 4, "0", "500") = 0
    profit_percent: Num("Profit", 4, "0", "500") = 0
    profit_base: str = "subtotal"
    notes: Optional[str] = Field(default=None, max_length=2000)


class LaborRateSetupUpdate(_SetupChecks):
    """Only what is sent changes; a list sent replaces the list."""

    name: Optional[str] = Field(default=None, max_length=120)
    is_default: Optional[bool] = None
    prepared_for: Optional[str] = Field(default=None, max_length=200)
    ss_percent: Optional[_pct("Social Security")] = None
    medicare_percent: Optional[_pct("Medicare")] = None
    futa_percent: Optional[_pct("Federal unemployment")] = None
    suta_percent: Optional[_pct("State unemployment")] = None
    wc_percent: Optional[_pct("Workers' compensation")] = None
    wc_include_overtime_premium: Optional[bool] = None
    wc_overrides: Optional[list[WcOverrideIn]] = Field(default=None, max_length=200)
    gl_percent: Optional[_pct("General liability insurance")] = None
    gl_base: Optional[str] = None
    extra_lines: Optional[list[AddedLineIn]] = Field(default=None, max_length=30)
    overhead_percent: Optional[Num("Overhead", 4, "0", "500")] = None
    profit_percent: Optional[Num("Profit", 4, "0", "500")] = None
    profit_base: Optional[str] = None
    notes: Optional[str] = Field(default=None, max_length=2000)
