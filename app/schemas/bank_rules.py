from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, BeforeValidator, Field, field_validator

from app.schemas.common import (
    MAX_LINE_AMOUNT,
    StrictModel,
    WholeCents,
    _blank_to_none,
    clean_line_cost_type,
)

# A rule's amount (#1351): the smallest and the largest amount a line it
# matches has, compared without the sign to the cent, and the direction.
# A blank box is no amount; a figure finer than a cent is refused, not
# rounded, as every money field is (#747).
RuleAmount = Annotated[
    Optional[WholeCents("A rule's amount")], BeforeValidator(_blank_to_none)
]
DIRECTIONS = {"in": "Money in", "out": "Money out"}
# how a pattern is matched (bank_rules_engine._matches); the description's
# match type is one of them, as the form offers
MatchType = Literal["contains", "starts_with", "exact"]


def check_rule_amount(v: Optional[Decimal]) -> Optional[Decimal]:
    if v is None:
        return None
    if v < 0:
        raise ValueError(
            "A rule's amount is entered without a minus sign; pick Money out "
            "under Direction for money leaving the account."
        )
    if v > MAX_LINE_AMOUNT:
        raise ValueError(f"A rule's amount must be {MAX_LINE_AMOUNT:,} or less.")
    return v


def check_direction(v) -> Optional[str]:
    if v is None:
        return None
    text = str(v).strip().lower()
    if not text:
        return None
    if text not in DIRECTIONS:
        raise ValueError(
            "Direction must be Money in, Money out, or blank for either. "
            "(API: amount_direction is in, out or null.)"
        )
    return text


class _RuleAmountFields(StrictModel):
    """The amount fields' checks, shared by create and update, and the
    cost type's shape (#1501)."""

    _cost_type = field_validator("cost_type", check_fields=False)(clean_line_cost_type)

    @field_validator("amount_min", "amount_max", check_fields=False)
    @classmethod
    def _amount(cls, v):
        return check_rule_amount(v)

    @field_validator("amount_direction", mode="before", check_fields=False)
    @classmethod
    def _direction(cls, v):
        return check_direction(v)


class BankRuleCreate(_RuleAmountFields):
    name: str
    pattern: str
    account_id: Optional[int] = None
    vendor_id: Optional[int] = None
    # the class and job a matched line comes in with (#675)
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    # where on that job its cost belongs (#1501): only with the rule's job;
    # a blank type is the code's own
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    # the customer for money in and the memo a matched line posts with
    # (#1075); the memo's length is checked in words by the route
    customer_id: Optional[int] = None
    memo: Optional[str] = None
    # the amount a matched line has (#1351); none of the three = any amount
    amount_min: RuleAmount = None
    amount_max: RuleAmount = None
    amount_direction: Optional[str] = None
    rule_type: str = "contains"
    # the description pattern and how it joins the payee pattern
    # (bank_rules_engine.DESCRIPTION_JOINS)
    description_pattern: Optional[str] = Field(default=None, max_length=200)
    description_rule_type: Optional[MatchType] = None
    description_join: Literal["none", "and", "or"] = "none"
    priority: int = 0
    is_active: bool = True


class BankRuleUpdate(_RuleAmountFields):
    name: Optional[str] = None
    pattern: Optional[str] = None
    account_id: Optional[int] = None
    vendor_id: Optional[int] = None
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    customer_id: Optional[int] = None
    memo: Optional[str] = None
    amount_min: RuleAmount = None
    amount_max: RuleAmount = None
    amount_direction: Optional[str] = None
    rule_type: Optional[str] = None
    description_pattern: Optional[str] = Field(default=None, max_length=200)
    description_rule_type: Optional[MatchType] = None
    description_join: Optional[Literal["none", "and", "or"]] = None
    priority: Optional[int] = None
    is_active: Optional[bool] = None


class BankRuleResponse(BaseModel):
    id: int
    name: str
    pattern: str
    account_id: Optional[int]
    vendor_id: Optional[int]
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    customer_id: Optional[int] = None
    memo: Optional[str] = None
    amount_min: Optional[Decimal] = None
    amount_max: Optional[Decimal] = None
    amount_direction: Optional[str] = None
    rule_type: str
    description_pattern: Optional[str] = None
    description_rule_type: Optional[str] = None
    description_join: str = "none"
    priority: int
    is_active: bool
    created_at: datetime
    # names for the list and the form (#493)
    account_name: Optional[str] = None
    vendor_name: Optional[str] = None
    class_name: Optional[str] = None
    job_name: Optional[str] = None
    customer_name: Optional[str] = None
    # the cost code's label, "03 30 00 Cast-in-Place Concrete" (#1501)
    cost_code_name: Optional[str] = None

    model_config = {"from_attributes": True}
