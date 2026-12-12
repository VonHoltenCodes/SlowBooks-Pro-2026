from datetime import date as dt_date, datetime
from decimal import Decimal
from typing import Annotated, List, Optional

from pydantic import BaseModel, BeforeValidator, Field, field_validator
from app.schemas.common import MAX_PERCENT, StrictModel, choice_error, whole_cents

from app.models.jobs import (
    CONTRACT_TYPES,
    JOB_STATUSES,
    SALES_TAX_TREATMENTS,
    SOV_KINDS,
)

# Money columns are Numeric(15, 2): anything larger overflows Postgres (a 500).
_MAX_MONEY = Decimal("9999999999999.99")
Money = Annotated[Decimal, Field(ge=0, le=_MAX_MONEY)]


def _money(label: str):
    """A Money field in whole cents, its sentence naming it by `label`
    (#1442: the form's box no longer stops a figure finer than a cent)."""
    return Annotated[Money, BeforeValidator(whole_cents(label))]


ContractAmount = _money("A contract amount")
# A scheduled value may be negative (a deduct alternate), but is still bounded.
SignedMoney = Annotated[Decimal, Field(ge=-_MAX_MONEY, le=_MAX_MONEY)]


def _clean_name(v):
    v = (v or "").strip()
    if not v:
        raise ValueError("Job name is required")
    if ":" in v:
        raise ValueError("Job name cannot contain ':' — pick the customer instead")
    return v


def _check_status(v):
    if v is None:
        return v
    v = v.strip().lower().replace(" ", "_")
    if v not in JOB_STATUSES:
        raise ValueError(f"status must be one of {', '.join(JOB_STATUSES)}")
    return v


class JobCreate(StrictModel):
    customer_id: int
    name: str
    job_number: Optional[str] = None
    status: str = "in_progress"
    job_type: Optional[str] = None
    description: Optional[str] = None
    site_address: Optional[str] = None
    start_date: Optional[dt_date] = None
    projected_end_date: Optional[dt_date] = None
    end_date: Optional[dt_date] = None
    contract_amount: Optional[ContractAmount] = None
    notes: Optional[str] = None
    # "Sales tax: charged" (true) or "exempt" (false), #864; left out,
    # charged. Exempt needs the certificate below.
    is_taxable: Optional[bool] = Field(
        None,
        description="Sales tax charged on the job's sales (true, the default) "
        "or the job exempt (false). Exempt needs the certificate's number, "
        "state and kind; new documents and new schedule-of-values lines for "
        "the job start untaxed.",
    )
    exempt_certificate_number: Optional[str] = Field(None, max_length=50)
    exempt_certificate_state: Optional[str] = Field(
        None, max_length=20, description="The state or jurisdiction."
    )
    exempt_certificate_kind: Optional[str] = Field(
        None,
        max_length=20,
        description="public_entity, nonprofit, resale or other.",
    )
    exempt_certificate_expires: Optional[dt_date] = None

    _name = field_validator("name")(_clean_name)
    _status = field_validator("status")(_check_status)


class JobUpdate(StrictModel):
    customer_id: Optional[int] = None
    name: Optional[str] = None
    job_number: Optional[str] = None
    status: Optional[str] = None
    job_type: Optional[str] = None
    description: Optional[str] = None
    site_address: Optional[str] = None
    start_date: Optional[dt_date] = None
    projected_end_date: Optional[dt_date] = None
    end_date: Optional[dt_date] = None
    contract_amount: Optional[ContractAmount] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None
    # Changing it changes the job's new documents only (#864); back to
    # charged clears the certificate.
    is_taxable: Optional[bool] = None
    exempt_certificate_number: Optional[str] = Field(None, max_length=50)
    exempt_certificate_state: Optional[str] = Field(None, max_length=20)
    exempt_certificate_kind: Optional[str] = Field(None, max_length=20)
    exempt_certificate_expires: Optional[dt_date] = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return None if v is None else _clean_name(v)

    _status = field_validator("status")(_check_status)


class JobResponse(BaseModel):
    id: int
    customer_id: int
    customer_name: str = ""
    name: str
    full_name: str = ""
    job_number: Optional[str] = None
    status: str
    job_type: Optional[str] = None
    description: Optional[str] = None
    site_address: Optional[str] = None
    start_date: Optional[dt_date] = None
    projected_end_date: Optional[dt_date] = None
    end_date: Optional[dt_date] = None
    contract_amount: Optional[Decimal] = None
    notes: Optional[str] = None
    is_active: bool
    is_taxable: bool = True
    exempt_certificate_number: Optional[str] = None
    exempt_certificate_state: Optional[str] = None
    exempt_certificate_kind: Optional[str] = None
    exempt_certificate_expires: Optional[dt_date] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class JobSummary(BaseModel):
    """Profitability figures for one job (all-time unless dated)."""

    job_id: Optional[int]
    job_name: str
    customer_id: Optional[int] = None
    customer_name: str = ""
    status: Optional[str] = None
    contract_amount: Optional[float] = None
    income: float = 0.0
    cogs: float = 0.0
    expenses: float = 0.0
    total_costs: float = 0.0
    gross_profit: float = 0.0
    net_income: float = 0.0
    margin_pct: Optional[float] = None
    committed_cost: float = 0.0  # remaining open commitment (not yet billed)
    committed_total: float = 0.0  # Σ of every non-draft commitment (#553)
    billed_to_date: float = 0.0  # Σ billed against commitments (#553)


# The choices as the contract form labels them (app/static/js/jobs.js).
_CONTRACT_TYPE_LABELS = dict(
    lump_sum="Lump sum", gmp="GMP (guaranteed max)", cost_plus="Cost-plus"
)
_TAX_TREATMENT_LABELS = dict(
    charge_owner="Charge sales tax to the owner",
    contractor_pays="Contractor pays tax on materials",
)
_SOV_KIND_LABELS = dict(
    work="Work",
    allowance="Allowance",
    contingency="Contingency",
    general_conditions="General conditions",
    insurance="Insurance",
    fee="Fee",
    bond="Bond",
    change_order="Change order",
)


def _check_contract_type(v):
    if v is None:
        return v
    v = v.strip().lower().replace(" ", "_").replace("-", "_")
    if v not in CONTRACT_TYPES:
        raise choice_error("Contract type", _CONTRACT_TYPE_LABELS, "contract_type")
    return v


def _bounded_markup(v):
    # at most what the Numeric(7, 4) column holds (1000 overflowed Postgres)
    if v is not None and not (-100 < v <= MAX_PERCENT):
        raise ValueError(
            f"Change-order markup must be above -100% and at most {MAX_PERCENT}%."
        )
    return v


class ContractTerms(StrictModel):
    """The PUT body for a job's contract terms. Every field is optional —
    a field left out is unchanged; a field sent as null clears it."""

    contract_type: Optional[str] = None
    contract_amount: Optional[ContractAmount] = None
    fee_pct: Optional[Decimal] = None
    fee_amount: Optional[_money("A fixed fee")] = None
    cap_amount: Optional[_money("A cap")] = None
    contingency_amount: Optional[_money("A contingency")] = None
    retainage_pct: Optional[Decimal] = None
    co_markup_pct: Optional[Decimal] = None
    contract_date: Optional[dt_date] = None
    # "charge_owner" (null) or "contractor_pays" (models.jobs)
    sales_tax_treatment: Optional[str] = None

    _type = field_validator("contract_type")(_check_contract_type)
    _comarkup = field_validator("co_markup_pct")(_bounded_markup)

    @field_validator("sales_tax_treatment")
    @classmethod
    def _tax_treatment(cls, v):
        if v is not None and v not in SALES_TAX_TREATMENTS:
            raise choice_error(
                "Sales tax", _TAX_TREATMENT_LABELS, "sales_tax_treatment"
            )
        return v

    @field_validator("fee_pct")
    @classmethod
    def _fee_pct(cls, v):
        if v is not None and not (0 <= v <= 100):
            raise ValueError("Fee must be between 0 and 100%.")
        return v

    @field_validator("retainage_pct")
    @classmethod
    def _retainage(cls, v):
        if v is not None and not (0 <= v <= 100):
            raise ValueError("Retainage must be between 0 and 100%.")
        return v


class SovLineIn(StrictModel):
    # The existing line this row is (so a billed line round-trips by id, #555);
    # absent on a freshly added row.
    id: Optional[int] = None
    item_no: Optional[str] = Field(default=None, max_length=10)
    description: Optional[str] = Field(default=None, max_length=200)
    trade_package_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    # The income account the line's billing credits (null: 4050 Contract
    # Revenue) and whether its billing is taxed. Left out on a line that
    # round-trips by id, each keeps what the line had; a new line is taxed.
    revenue_account_id: Optional[int] = None
    is_taxable: Optional[bool] = None
    kind: str = "work"
    # A scheduled value may be negative — a deduct alternate carried onto the
    # schedule reduces the contract sum (#551 allows a deduct alternate).
    # It is in whole cents: 33.335 and 66.665 were rounded to 33.34 and
    # 66.67, and a 100.00 contract came to 100.01 with a -0.01 balance
    # (2.30.0 gate, #813); refused in a sentence, as a line's figures are
    # since #782.
    scheduled_value: Annotated[
        SignedMoney, BeforeValidator(whole_cents("A scheduled value"))
    ] = Decimal("0")

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        v = (v or "work").strip().lower()
        if v not in SOV_KINDS:
            raise choice_error("Kind", _SOV_KIND_LABELS, "kind")
        return v


class SovSave(StrictModel):
    lines: List[SovLineIn] = []


class SovLineOut(BaseModel):
    id: int
    line_no: int
    item_no: Optional[str] = None
    description: Optional[str] = None
    trade_package_id: Optional[int] = None
    trade_package_name: Optional[str] = None
    cost_code_id: Optional[int] = None
    cost_code_label: Optional[str] = None
    revenue_account_id: Optional[int] = None
    revenue_account_name: Optional[str] = None
    is_taxable: bool = True
    kind: str
    scheduled_value: Decimal
    source_estimate_id: Optional[int] = None

    model_config = {"from_attributes": True}


class ContractSummary(BaseModel):
    """The contract roll-up for one job — figures the Contract tab's tiles
    read. Additive; a job with no contract type still answers (the money
    fields fall back to the plain contract_amount)."""

    contract_type: Optional[str] = None
    contract_amount: Optional[float] = None
    original_contract_amount: Optional[float] = None
    changes: float = 0.0
    fee: float = 0.0
    fee_pct: Optional[float] = None
    fee_amount: Optional[float] = None
    cost_to_date: float = 0.0
    cap_amount: Optional[float] = None
    cap_remaining: Optional[float] = None
    contingency_amount: Optional[float] = None
    contingency_used: float = 0.0
    contingency_remaining: Optional[float] = None
    retainage_pct: Optional[float] = None
    co_markup_pct: Optional[float] = None
    contract_date: Optional[dt_date] = None
    sales_tax_treatment: str = "charge_owner"
    contract_estimate_id: Optional[int] = None
    sov_total: float = 0.0
    sov_balance: float = 0.0
    billed_to_date: float = 0.0
    billed_pct: Optional[float] = None
    # Change orders (#554): allowance draw-down per line and the CO roll-up.
    allowances: List[dict] = []
    change_orders: dict = {}
    # Progress billing (#555): owner deposits and owner-side retainage.
    deposits: dict = {}
    retainage: dict = {}


class SovSaveResponse(ContractSummary):
    # A sentence when the saved schedule does not add up to the contract sum.
    warnings: List[str] = []


class ContractResponse(BaseModel):
    contract: ContractSummary
    sov: List[SovLineOut] = []
    # The revenue account a row added to the grid starts on: the one every
    # line on the schedule credits, else none (4050 Contract Revenue).
    new_line_revenue_account_id: Optional[int] = None
    # Set by the terms save only: a sentence for a saved term that will quietly
    # do nothing (the contractor pays the tax with no use tax rate set).
    warnings: List[str] = []


class JobDetailResponse(JobResponse):
    summary: JobSummary
    contract: Optional[ContractSummary] = None
