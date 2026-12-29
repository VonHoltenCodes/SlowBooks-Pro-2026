"""Employee inputs contain hours and references, never identities or rates."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from app.schemas.common import StrictId, StrictModel

Hours = Annotated[Decimal, Field(ge=0, le=24, decimal_places=2, allow_inf_nan=False)]


class WeeklyRow(StrictModel):
    customer_id: StrictId | None = None
    job_id: StrictId | None = None
    work_type_id: StrictId
    billable: bool = False
    notes: str = Field(default="", max_length=2000)
    hours: list[Hours] = Field(min_length=7, max_length=7)


class WeeklySave(StrictModel):
    week: date
    version: str = Field(min_length=64, max_length=64)
    rows: list[WeeklyRow] = Field(max_length=100)
    submit: bool = False


class WeeklyReview(StrictModel):
    employee_id: StrictId
    week: date
    version: str = Field(min_length=64, max_length=64)
    approve: bool
    reason: str = Field(default="", max_length=2000)
