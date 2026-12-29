from pydantic import Field, StrictBool

from app.schemas.common import StrictId, StrictModel


class PauseUpdate(StrictModel):
    paused: StrictBool


class StatementBoxUpdate(StrictModel):
    """The customers whose monthly statement is turned on or off."""

    customer_ids: list[StrictId] = Field(min_length=1, max_length=20000)
    monthly_statement: StrictBool
