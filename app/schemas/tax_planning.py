"""Inputs to the stateless planning calculator; amounts are US dollars."""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[Decimal, Field(ge=0, le=100_000_000_000, decimal_places=2)]
SignedMoney = Annotated[
    Decimal, Field(ge=-100_000_000_000, le=100_000_000_000, decimal_places=2)
]
FilingStatus = Literal["single", "joint", "separate", "head"]


class PlanningModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AssetPlan(PlanningModel):
    # New equipment only; do not include its depreciation in ordinary expenses.
    basis: Money = Decimal(0)
    section179_election: Money = Decimal(0)
    other_section179_property: Money = Decimal(0)
    section179_income_limit: Money = Decimal(0)
    bonus: bool = False
    eligibility_confirmed: bool = False

    @model_validator(mode="after")
    def validate_election(self):
        if self.section179_election > self.basis:
            raise ValueError("Section 179 election cannot exceed eligible basis.")
        if (self.section179_election or self.bonus) and not self.eligibility_confirmed:
            raise ValueError("Confirm asset eligibility and placed-in-service year.")
        return self


class PlanningYear(PlanningModel):
    year: Literal[2026, 2027]
    gross_receipts: Money
    deductible_expenses: Money
    # Other ordinary taxable income EXCLUDES the wages below.
    other_income: Money = Decimal(0)
    own_wages: Money = Decimal(0)
    spouse_wages: Money = Decimal(0)
    # Optional covered-wage overrides (e.g. W-2 boxes 3/5 differ from box 1).
    own_ss_wages: Money | None = None
    household_medicare_wages: Money | None = None
    other_adjustments: Money = Decimal(0)
    itemized_deduction: Money | None = None
    # Cash flow independent of book/tax income (before new equipment and tax).
    cash_before_tax: SignedMoney
    assets: AssetPlan = Field(default_factory=AssetPlan)
    # Manual CPA computation for cooperatives, high income or complex QBI.
    reviewed_qbi_deduction: Money | None = None
    qbi_w2_wages: Money | None = None
    qbi_ubia: Money | None = None
    schedule_j_election: Money = Decimal(0)
    schedule_j_confirmed: bool = False


class PriorYear(PlanningModel):
    year: Literal[2023, 2024, 2025]
    filing_status: FilingStatus
    # CPA-adjusted Schedule J base-year taxable amount; may be negative.
    taxable_income: SignedMoney


class TimingChange(PlanningModel):
    kind: Literal[
        "income",
        "expense",
        "commodity",
        "prepaid_supplies",
        "crop_insurance",
        "weather_livestock",
    ]
    amount: Annotated[Money, Field(gt=0)]
    from_year: Literal[2026, 2027]
    eligibility_confirmed: bool = False
    note: str = Field(default="", max_length=500)


class YearOverride(PlanningModel):
    year: Literal[2026, 2027]
    assets: AssetPlan | None = None
    reviewed_qbi_deduction: Money | None = None
    qbi_w2_wages: Money | None = None
    qbi_ubia: Money | None = None
    schedule_j_election: Money | None = None
    schedule_j_confirmed: bool = False


class Scenario(PlanningModel):
    name: str = Field(min_length=1, max_length=100)
    changes: list[TimingChange] = Field(default_factory=list, max_length=40)
    overrides: list[YearOverride] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def unique_overrides(self):
        if len({x.year for x in self.overrides}) != len(self.overrides):
            raise ValueError("Only one override per year.")
        return self


class TaxPlan(PlanningModel):
    filing_status: FilingStatus
    business: Literal["sole_proprietor", "farm", "pass_through"]
    accounting_method: Literal["cash", "accrual"]
    # Pass-through means an owner's allocated amounts, not entity-level tax.
    # SE-covered ownership is explicit for partnerships; Schedule C/F is covered.
    pass_through_se: bool = False
    qbi_eligible: bool = True
    qbi_sstb: bool = False
    cooperative_patron: bool = False
    qbi_loss_carryforward: Money = Decimal(0)
    opening_cash: SignedMoney = Decimal(0)
    years: list[PlanningYear] = Field(min_length=2, max_length=2)
    prior_years: list[PriorYear] = Field(default_factory=list, max_length=3)
    scenarios: list[Scenario] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def validate_plan(self):
        if sorted(x.year for x in self.years) != [2026, 2027]:
            raise ValueError("Provide one 2026 and one 2027 projection.")
        if len({x.year for x in self.prior_years}) != len(self.prior_years):
            raise ValueError("Schedule J base years must be unique.")
        if self.filing_status != "joint" and any(x.spouse_wages for x in self.years):
            raise ValueError("Spouse wages are supported only for joint returns.")
        if len({s.name.strip().casefold() for s in self.scenarios}) != len(
            self.scenarios
        ):
            raise ValueError("Give each scenario a unique name.")
        if any(
            not s.name.strip() or s.name.strip().casefold() == "baseline"
            for s in self.scenarios
        ):
            raise ValueError("Scenario name must not be empty or Baseline.")
        return self
