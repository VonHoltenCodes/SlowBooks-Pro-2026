from datetime import date
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field, model_validator
from pydantic.json_schema import SkipJsonSchema
from app.schemas.common import StrictModel, WholeCents

from app.models.payroll import EmployeeRole, FilingStatus, PayFrequency, PayType
from app.schemas.benefits import PayStubBenefitResponse
from app.schemas.earnings_types import EarningsLineInput, PayStubEarningResponse


# ---------------------------------------------------------------------------
# Employees — 2020+ Form W-4 (no "allowances"), per-employee pay frequency
# ---------------------------------------------------------------------------
class EmployeeCreate(StrictModel):
    first_name: str
    last_name: str
    # The company's own number for the employee (2.33.1): letters, digits
    # and dashes, up to 20 characters; unique among employees, any case;
    # blank or null is none. Never a Social Security number: one shaped
    # like it is refused. Checked by the route (a sentence, not a
    # validation error).
    employee_number: Optional[str] = Field(
        default=None,
        description=(
            "The company's own employee number, as the company types it "
            "(letters, digits and dashes, up to 20 characters; unique among "
            "employees). Optional; blank clears it. Never a Social Security "
            "number."
        ),
    )
    ssn_last_four: Optional[str] = None
    # The full Social Security number, nine digits with or without dashes
    # (#1654): saved encrypted and never answered back (responses carry
    # has_full_ssn and the last four). "" or null clears it. Kept as text
    # whatever is sent, so a refusal is the route's sentence, not a
    # validation error that repeats the value.
    ssn: Optional[SkipJsonSchema[object] | str] = None
    # The password that locks this employee's emailed pay stubs (#1950):
    # "default" is the company-wide rule (last name and last four), "own" a
    # password set here for this employee. `stub_password` is write-only:
    # saved encrypted and never answered back (responses carry
    # has_stub_password). Both are an administrator's, signed in; an API
    # token sets neither. Kept as text whatever is sent, so a refusal is
    # the route's sentence, not a validation error that repeats the value.
    stub_password_mode: Optional[SkipJsonSchema[object] | str] = None
    stub_password: Optional[SkipJsonSchema[object] | str] = None
    pay_type: PayType = PayType.HOURLY
    pay_rate: WholeCents("A pay rate", float) = 0
    cost_rate: Optional[WholeCents("A cost rate", float)] = None
    burden_pct: Optional[float] = None
    employee_group_id: Optional[int] = None
    union_local_id: Optional[int] = None
    union_classification_id: Optional[int] = None
    union_member_number: Optional[str] = Field(default=None, max_length=40)
    # Typed against the model enums so a bad value is a 422 at the edge
    # instead of a LookupError at flush (an opaque 500).
    pay_frequency: PayFrequency = PayFrequency.BIWEEKLY
    filing_status: FilingStatus = FilingStatus.SINGLE
    # 2020+ Form W-4
    multiple_jobs: bool = False
    dependents_amount: WholeCents("The dependents amount", float) = 0
    other_income_annual: WholeCents("Other income", float) = 0
    deductions_annual: WholeCents("The deductions amount", float) = 0
    extra_withholding: WholeCents("Extra withholding", float) = 0
    address1: Optional[str] = None
    address2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    work_state: Optional[str] = None
    residence_state: Optional[str] = None
    wc_class_code: Optional[str] = None
    state_allowances: int = 0
    state_extra_withholding: WholeCents("State extra withholding", float) = 0
    state_rate_override: Optional[float] = None
    local_tax_rate: Optional[float] = None
    # Local tax jurisdictions (#1691). With either one set, local tax is
    # figured from them and local_tax_rate is not used.
    resident_tax_jurisdiction_id: Optional[int] = None
    work_tax_jurisdiction_id: Optional[int] = None
    # exempt from the Local Services Tax: low_income, or withheld_elsewhere
    lst_exempt: bool = False
    lst_exempt_reason: Optional[Literal["low_income", "withheld_elsewhere"]] = None
    # a more than 2% S corporation shareholder, family counted as one included
    scorp_shareholder: bool = False
    email: Optional[str] = None
    role: EmployeeRole = EmployeeRole.EMPLOYEE
    manager_id: Optional[int] = None
    hire_date: Optional[date] = None
    notes: Optional[str] = None


class EmployeeUpdate(StrictModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    # see EmployeeCreate.employee_number
    employee_number: Optional[str] = Field(
        default=None,
        description=(
            "The company's own employee number (letters, digits and dashes, "
            "up to 20 characters; unique among employees). Blank or null "
            "clears it. Never a Social Security number."
        ),
    )
    ssn_last_four: Optional[str] = None
    # see EmployeeCreate.ssn
    ssn: Optional[SkipJsonSchema[object] | str] = None
    # see EmployeeCreate.stub_password_mode
    stub_password_mode: Optional[SkipJsonSchema[object] | str] = None
    stub_password: Optional[SkipJsonSchema[object] | str] = None
    pay_type: Optional[PayType] = None
    pay_rate: Optional[WholeCents("A pay rate", float)] = None
    cost_rate: Optional[WholeCents("A cost rate", float)] = None
    burden_pct: Optional[float] = None
    employee_group_id: Optional[int] = None
    union_local_id: Optional[int] = None
    union_classification_id: Optional[int] = None
    union_member_number: Optional[str] = Field(default=None, max_length=40)
    pay_frequency: Optional[PayFrequency] = None
    filing_status: Optional[FilingStatus] = None
    multiple_jobs: Optional[bool] = None
    dependents_amount: Optional[WholeCents("The dependents amount", float)] = None
    other_income_annual: Optional[WholeCents("Other income", float)] = None
    deductions_annual: Optional[WholeCents("The deductions amount", float)] = None
    extra_withholding: Optional[WholeCents("Extra withholding", float)] = None
    address1: Optional[str] = None
    address2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    work_state: Optional[str] = None
    residence_state: Optional[str] = None
    wc_class_code: Optional[str] = None
    state_allowances: Optional[int] = None
    state_extra_withholding: Optional[WholeCents("State extra withholding", float)] = (
        None
    )
    state_rate_override: Optional[float] = None
    local_tax_rate: Optional[float] = None
    # Local tax jurisdictions (#1691). With either one set, local tax is
    # figured from them and local_tax_rate is not used.
    resident_tax_jurisdiction_id: Optional[int] = None
    work_tax_jurisdiction_id: Optional[int] = None
    # exempt from the Local Services Tax: low_income, or withheld_elsewhere
    lst_exempt: Optional[bool] = None
    lst_exempt_reason: Optional[Literal["low_income", "withheld_elsewhere"]] = None
    scorp_shareholder: Optional[bool] = None
    email: Optional[str] = None
    role: Optional[EmployeeRole] = None
    manager_id: Optional[int] = None
    hire_date: Optional[date] = None
    is_active: Optional[bool] = None
    notes: Optional[str] = None


class EmployeeResponse(BaseModel):
    id: int
    first_name: str
    last_name: str
    # the company's own number for the employee, or null (2.33.1)
    employee_number: Optional[str] = None
    ssn_last_four: Optional[str] = None
    # whether a full Social Security number is on file; the number itself is
    # read only through POST /api/employees/{id}/ssn (#1654)
    has_full_ssn: bool = False
    # which rule locks this employee's emailed pay stubs (default or own),
    # and whether a password of their own is on file; never the password
    # (#1950)
    stub_password_mode: str = "default"
    has_stub_password: bool = False
    pay_type: PayType
    pay_rate: float = 0
    cost_rate: Optional[float] = None
    burden_pct: Optional[float] = None
    employee_group_id: Optional[int] = None
    union_local_id: Optional[int] = None
    union_classification_id: Optional[int] = None
    union_member_number: Optional[str] = Field(default=None, max_length=40)
    pay_frequency: str = "biweekly"
    filing_status: str
    multiple_jobs: bool = False
    dependents_amount: float = 0
    other_income_annual: float = 0
    deductions_annual: float = 0
    extra_withholding: float = 0
    address1: Optional[str] = None
    address2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip: Optional[str] = None
    work_state: Optional[str] = None
    residence_state: Optional[str] = None
    wc_class_code: Optional[str] = None
    state_allowances: int = 0
    state_extra_withholding: float = 0
    state_rate_override: Optional[float] = None
    local_tax_rate: Optional[float] = None
    # Local tax jurisdictions (#1691). With either one set, local tax is
    # figured from them and local_tax_rate is not used.
    resident_tax_jurisdiction_id: Optional[int] = None
    work_tax_jurisdiction_id: Optional[int] = None
    # exempt from the Local Services Tax: low_income, or withheld_elsewhere
    lst_exempt: bool = False
    lst_exempt_reason: Optional[str] = None
    scorp_shareholder: bool = False
    email: Optional[str] = None
    role: EmployeeRole = EmployeeRole.EMPLOYEE
    manager_id: Optional[int] = None
    is_active: bool = True
    hire_date: Optional[date] = None
    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Pay runs / pay stubs
# ---------------------------------------------------------------------------
class PayStubInput(StrictModel):
    employee_id: int
    hours: float = 0  # total hours (hourly employees)
    regular_hours: Optional[float] = None
    overtime_hours: float = 0
    doubletime_hours: float = 0
    gross_override: Optional[float] = None  # explicit gross (bonuses / off-cycle runs)
    pretax_deductions: float = (
        0  # ad-hoc; the employee's benefit codes are applied automatically
    )
    posttax_deductions: float = 0
    reimbursements: float = 0  # non-taxable accountable-plan reimbursements
    supplemental: bool = False  # treat as supplemental wages (bonus/off-cycle)
    supplemental_method: str = "flat"  # "flat" 22% or "aggregate"
    work_state: Optional[str] = None  # per-stub work location (multi-state)
    use_time_entries: bool = (
        False  # pull approved time entries for the period instead of `hours`
    )
    # lines of the company's earnings types (#1690), added to the gross the
    # hours, the salary or gross_override make
    earnings: list[EarningsLineInput] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _check_non_negative(self):
        """Negative hours / deductions / overrides silently produce a $0
        paystub today (the tax engines clamp at zero, and the response just
        says total_gross=0). That's confusing UX and masks data-entry
        mistakes; reject at the boundary instead."""
        nonneg_fields = [
            ("hours", self.hours),
            ("overtime_hours", self.overtime_hours),
            ("doubletime_hours", self.doubletime_hours),
            ("pretax_deductions", self.pretax_deductions),
            ("posttax_deductions", self.posttax_deductions),
            ("reimbursements", self.reimbursements),
        ]
        if self.regular_hours is not None:
            nonneg_fields.append(("regular_hours", self.regular_hours))
        if self.gross_override is not None:
            nonneg_fields.append(("gross_override", self.gross_override))
        for name, val in nonneg_fields:
            if val is not None and val < 0:
                raise ValueError(f"{name} must be non-negative (got {val})")
        return self


class PayRunCreate(StrictModel):
    period_start: date
    period_end: date
    pay_date: date
    run_type: str = "regular"
    stubs: list[PayStubInput] = []
    # A person's tick on the pay run form (#1590): figure each state with no
    # tables of the pay date's year with the newest tables SlowBooks Pro
    # keeps for it. Left out of the API's published schema, and refused on
    # a request made with an API token: an AI assistant does not make this
    # choice.
    use_prior_state_tables: SkipJsonSchema[bool] = False


class PayStubUnionWageResponse(BaseModel):
    """Hours a union stub paid at one wage (#1654): where the wage came
    from (the local whose area the work was in, its sheet), the
    classification, the hours and the amount."""

    local_name: str
    sheet_label: str
    classification_name: str
    second_wage: bool = False
    wage: float = 0
    hours_regular: float = 0
    hours_overtime: float = 0
    hours_doubletime: float = 0
    amount: float = 0
    # what the line pays (the sheet's options): null = hours worked;
    # "minimum" daily minimum hours, "premium" an extra per hour,
    # "allowance" a daily allowance (its name, days and whether taxable)
    line_kind: Optional[str] = None
    extra_name: Optional[str] = None
    taxable: Optional[bool] = None
    days: Optional[int] = None
    model_config = {"from_attributes": True}


class PayStubUnionFundResponse(BaseModel):
    """A fund charged on a union stub for one classification on one home
    sheet (#1654)."""

    fund_id: Optional[int] = None
    fund_name: str
    local_name: str
    sheet_label: str
    classification_name: str
    paid_by: str
    basis: str
    hours_worked: float = 0
    hours_reported: float = 0
    base: float = 0
    rate: float = 0
    flat_amount: Optional[float] = None
    employee_amount: float = 0
    employer_amount: float = 0
    # what the sheet figured for the member when less was withheld (not
    # enough net pay); null when the full amount was withheld
    employee_amount_figured: Optional[float] = None
    charge_month: Optional[str] = None
    model_config = {"from_attributes": True}


class PayStubLocalTaxResponse(BaseModel):
    """A local tax on a stub (#1691): `kind` eit (earned income tax) or lst
    (Local Services Tax), the jurisdiction it is owed to, and how it was
    figured, frozen with the stub."""

    kind: str
    jurisdiction_id: int
    jurisdiction_name: str
    state: str
    work_name: Optional[str] = None
    work_code: Optional[str] = None
    resident_name: Optional[str] = None
    resident_code: Optional[str] = None
    wages: float = 0
    # percent; whose rate it was: "resident" or "nonresident"
    rate: float = 0
    rate_basis: Optional[str] = None
    resident_rate: Optional[float] = None
    nonresident_rate: Optional[float] = None
    amount: float = 0
    # Local Services Tax: the year's amount, what an exempt stub left out,
    # and how much of `amount` made up for shares left out before
    annual_amount: Optional[float] = None
    waived_amount: float = 0
    catch_up_amount: float = 0
    bill_id: Optional[int] = None
    model_config = {"from_attributes": True}


class PayStubResponse(BaseModel):
    id: int
    employee_id: int
    employee_name: Optional[str] = None
    # True when the employee has an active direct-deposit account, so the
    # run's ACH file pays this stub; False means pay it by check.
    direct_deposit: bool = False
    hours: float = 0
    regular_hours: float = 0
    overtime_hours: float = 0
    doubletime_hours: float = 0
    gross_pay: float = 0
    federal_tax: float = 0
    state_tax: float = 0
    state_other_employee: float = 0
    ss_tax: float = 0
    medicare_tax: float = 0
    pretax_deductions: float = 0
    posttax_deductions: float = 0
    garnishments: float = 0
    reimbursements: float = 0
    net_pay: float = 0
    work_state: Optional[str] = None
    employer_ss_tax: float = 0
    employer_medicare_tax: float = 0
    futa_tax: float = 0
    suta_tax: float = 0
    state_other_employer: float = 0
    employer_benefits: float = 0
    benefits: list[PayStubBenefitResponse] = []
    # a union employee's stub (#1654): the hours by classification with the
    # wage used, and each fund line; empty on every other stub
    union_wages: list[PayStubUnionWageResponse] = []
    union_funds: list[PayStubUnionFundResponse] = []
    # lines of the company's earnings types (#1690), part of gross_pay but
    # for the ones not paid in cash (`non_cash`, #1729)
    earnings: list[PayStubEarningResponse] = []
    # figured from local tax jurisdictions (#1691); part of
    # state_other_employee. Empty on a stub with the flat local rate.
    local_taxes: list[PayStubLocalTaxResponse] = []
    # how the stub was figured, when it needs saying: "work state missing",
    # the L&I hours of a salaried stub with none entered (#818, #826)
    notes: list[str] = []
    model_config = {"from_attributes": True}


class PayRunResponse(BaseModel):
    id: int
    period_start: date
    period_end: date
    pay_date: date
    status: str
    run_type: str = "regular"
    total_gross: float = 0
    total_net: float = 0
    total_taxes: float = 0
    total_employer_taxes: float = 0
    total_employer_benefits: float = 0
    burden_job_cost_id: Optional[int] = None
    # A draft figured before an employee's opening YTD changed (#433).
    stale_reason: Optional[str] = None
    # The states figured with an earlier year's tables by a person's choice
    # when the run was made (#1590): "GA:2026,IL:2026"; None otherwise.
    prior_state_tables: Optional[str] = None
    # That choice said in sentences ("Tennessee figured with 2026 tables
    # (chosen when the run was made)."; a state whose published figures of
    # the run's year were used has its own, naming them, #1392), for the box
    # shown when the run is made and the badge in the list; also the first
    # of `notes`.
    tables_choice: list[str] = []
    stubs: list[PayStubResponse] = []
    # Set on create only: time left unapproved in the period, not paid.
    warnings: list[str] = []
    # The run's own sentences, once each: which paid-leave employer share
    # applied by the company's setting, and why (#825).
    notes: list[str] = []
    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Year-to-date / employee bank accounts
# ---------------------------------------------------------------------------
class YTDResponse(BaseModel):
    employee_id: int
    year: int
    gross: float = 0
    federal: float = 0
    state: float = 0
    state_other: float = 0
    # withheld for local tax jurisdictions (#1691), not part of state_other
    local_income_tax: float = 0
    local_services_tax: float = 0
    ss: float = 0
    medicare: float = 0
    pretax_deductions: float = 0
    net: float = 0


# ---------------------------------------------------------------------------
# Opening YTD balances (#433) — what was paid before the first SlowBooks run
# ---------------------------------------------------------------------------
class OpeningStateInput(StrictModel):
    """One state's figures for one quarter. SUTA is a state's own: its
    wage base fills from its own wages. Every figure here and in a
    quarter or a benefit is in whole cents: 10.005 was stored as 10.01
    without a word (#1442)."""

    state: str
    wages: WholeCents("State wages") = Decimal("0")
    withholding: WholeCents("State withholding") = Decimal("0")
    suta_wages: WholeCents("SUTA wages") = Decimal("0")
    suta_tax: WholeCents("SUTA tax") = Decimal("0")
    other_employee: WholeCents("Other (employee)") = Decimal("0")
    other_employer: WholeCents("Other (employer)") = Decimal("0")


class OpeningBenefitInput(StrictModel):
    benefit_code_id: int
    employee_amount: WholeCents("A benefit's employee amount") = Decimal("0")
    employer_amount: WholeCents("A benefit's employer amount") = Decimal("0")


class OpeningQuarterInput(StrictModel):
    """What the old system paid in one calendar quarter (1-4), as its
    payroll reports show it: the 941 for the quarter carries these."""

    quarter: int
    gross: WholeCents("Gross") = Decimal("0")
    federal_tax: WholeCents("Federal withholding") = Decimal("0")
    ss_wages: WholeCents("SS wages") = Decimal("0")
    ss_tax: WholeCents("SS tax") = Decimal("0")
    employer_ss_tax: WholeCents("Employer SS tax") = Decimal("0")
    medicare_wages: WholeCents("Medicare wages") = Decimal("0")
    medicare_tax: WholeCents("Medicare tax") = Decimal("0")
    employer_medicare_tax: WholeCents("Employer Medicare tax") = Decimal("0")
    futa_wages: WholeCents("FUTA wages") = Decimal("0")
    futa_tax: WholeCents("FUTA tax") = Decimal("0")
    pretax_deductions: WholeCents("Pre-tax deductions") = Decimal("0")
    posttax_deductions: WholeCents("Post-tax deductions") = Decimal("0")
    garnishments: WholeCents("Garnishments") = Decimal("0")
    net: WholeCents("Net") = Decimal("0")
    states: list[OpeningStateInput] = []


class PayrollOpeningInput(StrictModel):
    """An employee's opening balance for a year: the old system's figures
    quarter by quarter through `as_of`, the day before the first SlowBooks
    pay run. Benefit amounts are for the year. Once a run in the year is
    processed for the employee a change needs `reason` (it is a
    correction, and the audit trail keeps it)."""

    year: int
    as_of: date
    note: Optional[str] = None
    quarters: list[OpeningQuarterInput] = []
    benefits: list[OpeningBenefitInput] = []
    reason: Optional[str] = None


class W2Box12AmountInput(StrictModel):
    """A W-2 box 12 amount entered for an employee and a year (#1924).
    `code` is TT, the year's qualified overtime: the premium part of the
    overtime the Fair Labor Standards Act requires. `amount` null takes the
    entry away; 0 says there is none to report."""

    year: int = Field(ge=1900, le=9999)
    code: str = "TT"
    amount: Optional[WholeCents("The box 12 amount")] = Field(
        default=None, ge=0, le=Decimal("9999999999.99")
    )


class BankAccountCreate(StrictModel):
    nickname: Optional[str] = None
    account_kind: str = "checking"
    routing_number: str
    account_number: str
    deposit_type: str = "full"
    deposit_value: float = 0
    priority: int = 0


class BankAccountUpdate(StrictModel):
    nickname: Optional[str] = None
    deposit_type: Optional[str] = None
    deposit_value: Optional[float] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None


class BankAccountResponse(BaseModel):
    id: int
    employee_id: int
    nickname: Optional[str] = None
    account_kind: str
    account_last_four: Optional[str] = None
    deposit_type: str
    deposit_value: float = 0
    priority: int = 0
    prenote_status: str
    is_active: bool = True
    model_config = {"from_attributes": True}
