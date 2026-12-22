"""Brokerage (#1696): agents, commission plans, charges and deals. Every
refusal is a sentence the person reads."""

import re
from datetime import date as dt_date
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import AfterValidator, Field, field_validator, model_validator

from app.models.brokerage import (
    DEAL_TYPES,
    DEPOSIT_CLOCKS,
    DIRECTION_KINDS,
    DISPUTE_OUTCOMES,
    FEE_KINDS,
    HOLDER_KINDS,
    OWN_KINDS,
    PAID_BY,
    PERCENT_OF,
    RELEASE_REASONS,
    SIDES,
    TIER_METHODS,
    TIMINGS,
    TRUST_KINDS,
)
from app.schemas.common import StrictId, StrictModel, WholeCents
from app.schemas.union_payroll import Num

MOST = Decimal("9999999999.99")


def _amount(label: str, above_zero: bool = False):
    """A money figure in whole cents, 0 or more (or above 0)."""

    def check(v: Decimal) -> Decimal:
        if v is not None and (v < 0 or (above_zero and v == 0)):
            least = "more than 0" if above_zero else "0 or more"
            raise ValueError(f"{label} must be {least}.")
        if v is not None and v > MOST:
            raise ValueError(f"{label} is too large.")
        return v

    return Annotated[WholeCents(label), AfterValidator(check)]


def _choice(value, allowed, sentence):
    if value is not None and value not in allowed:
        raise ValueError(sentence)
    return value


AgentPercent = Num("The agent's percent", 4, high="100")


class _Tidy(StrictModel):
    """Text comes in trimmed, and a blank is none."""

    @field_validator("*", mode="before")
    @classmethod
    def _trim(cls, v):
        if isinstance(v, str):
            return v.strip() or None
        return v


# --- Commission plans ------------------------------------------------------
class PlanTierIn(_Tidy):
    threshold: _amount("A tier's commission", above_zero=True)
    agent_percent: AgentPercent


class PlanFeeIn(_Tidy):
    name: str = Field(max_length=120)
    kind: str = "fee"
    timing: str = "before_split"
    percent: Optional[Num("A fee's percent", 4, high="100")] = None
    percent_of: str = "commission"
    amount: Optional[_amount("A fee's amount")] = None
    payee_vendor_id: Optional[StrictId] = None

    @model_validator(mode="after")
    def _whole(self):
        _choice(
            self.kind,
            FEE_KINDS,
            "A plan takes a per-deal fee, a franchise fee or a team split.",
        )
        _choice(
            self.timing,
            TIMINGS,
            "A fee is taken before the split, from the agent's share or from the "
            "company's share.",
        )
        _choice(
            self.percent_of,
            PERCENT_OF,
            "A fee's percent is of the commission or of what is left.",
        )
        if (self.percent is None) == (self.amount is None):
            raise ValueError(
                f"{self.name}: enter a percent or an amount, one and not both."
            )
        if self.kind == "franchise" and self.payee_vendor_id is None:
            raise ValueError(f"{self.name}: choose who the franchise fee is paid to.")
        if self.kind == "team" and self.payee_vendor_id is not None:
            raise ValueError(
                f"{self.name}: a team split is paid to the team's lead, so it takes "
                "no other payee."
            )
        if (
            self.timing == "company_share"
            and self.kind == "fee"
            and self.payee_vendor_id is None
        ):
            raise ValueError(
                f"{self.name}: a fee taken from the company's share needs someone it "
                "is paid to."
            )
        return self


class _PlanChecks(_Tidy):
    @field_validator("tier_method", check_fields=False)
    @classmethod
    def _method(cls, v):
        return _choice(
            v,
            TIER_METHODS,
            "A deal that reaches a tier is split at it, or the next deal starts it.",
        )

    @field_validator("referral_timing", check_fields=False)
    @classmethod
    def _timing(cls, v):
        return _choice(
            v,
            TIMINGS,
            "Referral fees are taken before the split, from the agent's share or "
            "from the company's share.",
        )

    @field_validator("tiers", check_fields=False)
    @classmethod
    def _tiers(cls, v):
        seen = [t.threshold for t in v or []]
        if len(seen) != len(set(seen)):
            raise ValueError("Two tiers start at the same commission.")
        return v


class CommissionPlanCreate(_PlanChecks):
    name: str = Field(max_length=120)
    agent_percent: AgentPercent
    tier_method: str = "split_deal"
    cap_amount: Optional[_amount("The cap")] = None
    referral_timing: str = "before_split"
    notes: Optional[str] = None
    is_active: bool = True
    tiers: list[PlanTierIn] = []
    fees: list[PlanFeeIn] = []


class CommissionPlanUpdate(_PlanChecks):
    name: Optional[str] = Field(None, max_length=120)
    agent_percent: Optional[AgentPercent] = None
    tier_method: Optional[str] = None
    cap_amount: Optional[_amount("The cap")] = None
    referral_timing: Optional[str] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None
    tiers: Optional[list[PlanTierIn]] = None
    fees: Optional[list[PlanFeeIn]] = None


# --- Teams and agents ------------------------------------------------------
class TeamCreate(_Tidy):
    name: str = Field(max_length=120)


class TeamUpdate(_Tidy):
    name: Optional[str] = Field(None, max_length=120)
    is_active: Optional[bool] = None


class _AgentFields(_Tidy):
    license_number: Optional[str] = Field(None, max_length=100)
    license_expires: Optional[dt_date] = None
    start_date: Optional[dt_date] = None
    team_id: Optional[StrictId] = None
    plan_id: Optional[StrictId] = None
    opening_date: Optional[dt_date] = None
    customer_id: Optional[StrictId] = None
    office: Optional[str] = Field(None, max_length=120)
    notes: Optional[str] = None


class AgentCreate(_AgentFields):
    # an existing vendor, or the name of a new one
    vendor_id: Optional[StrictId] = None
    name: Optional[str] = Field(None, max_length=200)
    plan_year_month: int = Field(1, ge=1, le=12)
    plan_year_day: int = Field(1, ge=1, le=31)
    leads_team: bool = False
    opening_commission: _amount("Commission already brought in") = Decimal("0")
    opening_company_share: _amount("The company's share so far") = Decimal("0")

    @model_validator(mode="after")
    def _one_vendor(self):
        if (self.vendor_id is None) == (self.name is None):
            raise ValueError("Choose the agent's vendor, or enter a new agent's name.")
        return self


class AgentUpdate(_AgentFields):
    plan_year_month: Optional[int] = Field(None, ge=1, le=12)
    plan_year_day: Optional[int] = Field(None, ge=1, le=31)
    leads_team: Optional[bool] = None
    opening_commission: Optional[_amount("Commission already brought in")] = None
    opening_company_share: Optional[_amount("The company's share so far")] = None
    is_active: Optional[bool] = None


# --- What an agent owes ----------------------------------------------------
class ChargeCreate(_Tidy):
    date: dt_date
    description: str = Field(max_length=200)
    amount: _amount("A charge", above_zero=True)


class ChargeUpdate(_Tidy):
    date: Optional[dt_date] = None
    description: Optional[str] = Field(None, max_length=200)
    amount: Optional[_amount("A charge", above_zero=True)] = None


class BillChargesIn(StrictModel):
    charge_ids: list[StrictId] = Field(min_length=1)
    date: Optional[dt_date] = None


# --- Deals -----------------------------------------------------------------
class DealAgentIn(_Tidy):
    agent_id: StrictId
    share_percent: Num("An agent's percent of the commission", 4, high="100")
    plan_id: Optional[StrictId] = None
    paid_at_closing: bool = False
    charges_limit: Optional[_amount("The most to take toward charges")] = None


class DealReferralIn(_Tidy):
    vendor_id: StrictId
    percent: Optional[Num("A referral fee's percent", 4, high="100")] = None
    amount: Optional[_amount("A referral fee")] = None
    paid_at_closing: bool = False

    @model_validator(mode="after")
    def _one(self):
        if (self.percent is None) == (self.amount is None):
            raise ValueError(
                "A referral fee is a percent or an amount, one and not both."
            )
        return self


class _DealChecks(_Tidy):
    @field_validator("deal_type", check_fields=False)
    @classmethod
    def _type(cls, v):
        return _choice(v, DEAL_TYPES, "A deal is a sale or a lease.")

    @field_validator("side", check_fields=False)
    @classmethod
    def _side(cls, v):
        return _choice(
            v, SIDES, "The side is the listing side, the buyer side or both."
        )

    @field_validator("agents", check_fields=False)
    @classmethod
    def _agents(cls, v):
        seen = [a.agent_id for a in v or []]
        if len(seen) != len(set(seen)):
            raise ValueError("The same agent is on the deal twice.")
        return v

    @model_validator(mode="after")
    def _one_commission(self):
        if self.commission_percent is not None and self.commission_amount is not None:
            raise ValueError(
                "The commission is a percent of the price or an amount, not both."
            )
        return self


class _DealFields(_DealChecks):
    property_city: Optional[str] = Field(None, max_length=100)
    property_state: Optional[str] = Field(None, max_length=2)
    property_zip: Optional[str] = Field(None, max_length=20)
    commission_percent: Optional[Num("The commission percent", 4, high="100")] = None
    commission_amount: Optional[_amount("The commission")] = None
    contract_date: Optional[dt_date] = None
    expected_closing_date: Optional[dt_date] = None
    lead_source: Optional[str] = Field(None, max_length=120)
    office: Optional[str] = Field(None, max_length=120)
    commission_from_trust: Optional[_amount("The commission from trust")] = None
    closing_company: Optional[str] = Field(None, max_length=200)
    closing_company_address: Optional[str] = Field(None, max_length=500)
    closing_file_number: Optional[str] = Field(None, max_length=60)
    notes: Optional[str] = None


class DealCreate(_DealFields):
    customer_id: StrictId
    property_address: str = Field(max_length=180)
    deal_type: str = "sale"
    side: str
    price: _amount("The price") = Decimal("0")
    agents: list[DealAgentIn] = []
    referrals: list[DealReferralIn] = []


class DealUpdate(_DealFields):
    customer_id: Optional[StrictId] = None
    property_address: Optional[str] = Field(None, max_length=180)
    deal_type: Optional[str] = None
    side: Optional[str] = None
    price: Optional[_amount("The price")] = None
    # pending or fell_through; closed and pending again are Close and Reopen
    status: Optional[str] = None
    agents: Optional[list[DealAgentIn]] = None
    referrals: Optional[list[DealReferralIn]] = None

    @field_validator("status")
    @classmethod
    def _status(cls, v):
        return _choice(
            v,
            ("pending", "fell_through"),
            "A deal is marked pending or fell through here. Use Close deal to close it.",
        )


class CloseDealIn(StrictModel):
    date: dt_date
    # where the commission check goes; blank is Undeposited Funds
    deposit_account_id: Optional[StrictId] = None


# --- Earnest money ---------------------------------------------------------
class TrustAccountIn(StrictModel):
    account_id: StrictId


class TrustReceiptIn(_Tidy):
    """A receipt's own facts, which post nothing."""

    deposited_date: Optional[dt_date] = None
    deposit_clock: Optional[str] = None
    paid_by: Optional[str] = None
    on_behalf_of: Optional[str] = Field(None, max_length=200)
    receipt_given_date: Optional[dt_date] = None

    @field_validator("deposit_clock")
    @classmethod
    def _clock(cls, v):
        return _choice(
            v,
            DEPOSIT_CLOCKS,
            "The time to deposit the money runs from the contract or from the day it "
            "was received.",
        )

    @field_validator("paid_by")
    @classmethod
    def _paid_by(cls, v):
        return _choice(
            v,
            PAID_BY,
            "Money is received by check, in cash, electronically or another way.",
        )


class TrustEntryIn(TrustReceiptIn):
    kind: str
    account_id: StrictId
    date: dt_date
    amount: _amount("The amount", above_zero=True)
    party: Optional[str] = Field(None, max_length=200)
    reference: Optional[str] = Field(None, max_length=60)
    memo: Optional[str] = Field(None, max_length=500)
    # the operating bank account a commission is moved to
    to_account_id: Optional[StrictId] = None

    @model_validator(mode="after")
    def _whole(self):
        _choice(
            self.kind,
            TRUST_KINDS,
            "Money in trust is received, paid out, or moved as commission.",
        )
        if self.kind == "receipt" and self.party is None:
            raise ValueError("Enter who the money came from.")
        if self.kind not in ("receipt", "commission") and self.party is None:
            raise ValueError("Enter who the money is paid to.")
        if (self.to_account_id is not None) != (self.kind == "commission"):
            raise ValueError(
                "Choose the operating bank account the commission is moved to."
                if self.kind == "commission"
                else "Only the commission is moved to another bank account."
            )
        if self.kind != "receipt" and any(
            getattr(self, key) is not None for key in TrustReceiptIn.model_fields
        ):
            raise ValueError(
                "When money was deposited and how it was paid belong to a receipt."
            )
        return self


class EscrowRecordIn(_Tidy):
    """What a state's trust account rule asks a deal to record."""

    seller_names: Optional[str] = Field(None, max_length=400)
    buyer_names: Optional[str] = Field(None, max_length=400)
    contract_date: Optional[dt_date] = None
    notice_date: Optional[dt_date] = None
    direction_kind: Optional[str] = None
    direction_date: Optional[dt_date] = None
    direction_note: Optional[str] = Field(None, max_length=400)
    disputed_date: Optional[dt_date] = None
    dispute_note: Optional[str] = Field(None, max_length=500)
    dispute_outcome: Optional[str] = None
    dispute_outcome_date: Optional[dt_date] = None

    @field_validator("direction_kind")
    @classmethod
    def _direction(cls, v):
        return _choice(
            v,
            DIRECTION_KINDS,
            "Money is paid out under a written direction, the signed contract or a "
            "court order.",
        )

    @field_validator("dispute_outcome")
    @classmethod
    def _outcome(cls, v):
        return _choice(
            v,
            DISPUTE_OUTCOMES,
            "A dispute ends with a written release, a civil action, or the money "
            "turned over to the State.",
        )


class TrustAccountDetailsIn(_Tidy):
    """What is kept about a trust account besides its money. The account
    number left out keeps the one saved, and blank clears it."""

    bank_name: Optional[str] = Field(None, max_length=100)
    bank_address: Optional[str] = Field(None, max_length=500)
    account_number: Optional[str] = Field(None, max_length=17)
    own_minimum: Optional[_amount("The bank's minimum")] = None
    own_minimum_proof: Optional[str] = Field(None, max_length=300)
    deal_id: Optional[StrictId] = None

    @field_validator("account_number")
    @classmethod
    def _digits(cls, v):
        if v and not re.fullmatch(r"[0-9][0-9-]*", v):
            raise ValueError(
                "The account number is digits, with dashes where the bank prints "
                "them, up to 17 characters."
            )
        return v


class OwnFundsIn(_Tidy):
    kind: str
    date: dt_date
    amount: _amount("The amount", above_zero=True)
    other_account_id: Optional[StrictId] = None
    reference: Optional[str] = Field(None, max_length=60)
    memo: Optional[str] = Field(None, max_length=500)

    @field_validator("kind")
    @classmethod
    def _kind(cls, v):
        return _choice(
            v,
            OWN_KINDS,
            "The brokerage's own money is put in, taken by the bank as a service "
            "charge, or taken out.",
        )


class TrustStatementIn(StrictModel):
    statement_date: dt_date
    received_date: dt_date
    reconciled_date: Optional[dt_date] = None

    @model_validator(mode="after")
    def _in_order(self):
        if self.received_date < self.statement_date:
            raise ValueError("A statement is received on or after the day it ends.")
        if self.reconciled_date and self.reconciled_date < self.received_date:
            raise ValueError("A statement is reconciled on or after it is received.")
        return self


class TrustRulesIn(_Tidy):
    # a two-letter code; none is the company's own state
    state: Optional[str] = Field(None, max_length=2)
    closed_days: list[dt_date] = Field(default=[], max_length=200)


class _HeldChecks(_Tidy):
    @field_validator("holder_kind", check_fields=False)
    @classmethod
    def _holder(cls, v):
        return _choice(
            v,
            HOLDER_KINDS,
            "The holder is a title company, a closing company, an attorney, the "
            "other brokerage or someone else.",
        )

    @field_validator("release_reason", check_fields=False)
    @classmethod
    def _reason(cls, v):
        return _choice(
            v,
            RELEASE_REASONS,
            "Earnest money is released at the closing, or because the deal fell "
            "through.",
        )


class EarnestHeldCreate(_HeldChecks):
    holder_kind: str
    holder_name: str = Field(max_length=200)
    amount: _amount("The amount", above_zero=True)
    delivered_date: Optional[dt_date] = None
    released_date: Optional[dt_date] = None
    release_reason: Optional[str] = None
    released_to: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=500)


class EarnestHeldUpdate(_HeldChecks):
    holder_kind: Optional[str] = None
    holder_name: Optional[str] = Field(None, max_length=200)
    amount: Optional[_amount("The amount", above_zero=True)] = None
    delivered_date: Optional[dt_date] = None
    released_date: Optional[dt_date] = None
    release_reason: Optional[str] = None
    released_to: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=500)
