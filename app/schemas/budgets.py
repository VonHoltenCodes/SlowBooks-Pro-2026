from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field
from app.schemas.common import StrictModel


class BudgetCreate(StrictModel):
    """One account's budget for one slot of a year: a calendar ``month``
    (1-12) of calendar ``year`` on the Months fiscal calendar, or a fiscal
    ``period`` of the fiscal year named ``year`` (FY2026 is 2026) on a
    period fiscal calendar (#1504). Give one of the two, never both;
    GET /api/budgets/calendar says which this company takes and how many
    periods the year has."""

    account_id: int
    year: int
    month: Optional[int] = Field(
        default=None,
        description="Calendar month, 1-12 (a company on the Months fiscal calendar).",
    )
    period: Optional[int] = Field(
        default=None,
        description="Fiscal period number, 1 to the year's period count (a "
        "company on a period fiscal calendar, #1504).",
    )
    amount: Decimal = Decimal("0")


class BudgetUpdate(StrictModel):
    amount: Optional[Decimal] = None


class BudgetResponse(BaseModel):
    id: int
    account_id: int
    year: int
    month: Optional[int] = None
    period: Optional[int] = None
    amount: Decimal
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
