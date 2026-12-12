from decimal import Decimal
from typing import Annotated, Optional

from pydantic import BaseModel, BeforeValidator, field_validator

from app.schemas.common import StrictModel, _finer_than_cents, _plain


def _two_places(value):
    """A garnishment's amount is dollars or a percent, kept to two decimal
    places (#1442: the form's box no longer stops a finer figure itself)."""
    if value is None or isinstance(value, bool):
        return value
    try:
        exact = Decimal(str(value).strip())
    except (ArithmeticError, ValueError, TypeError):
        return value
    if _finer_than_cents(exact):
        raise ValueError(
            f"A garnishment amount is kept to two decimal places; {_plain(exact)} isn't."
        )
    return value


# --- Garnishment orders ----------------------------------------------------
class GarnishmentOrderCreate(StrictModel):
    employee_id: int
    garnishment_type: str = "creditor"
    calc_method: str = "fixed"
    amount: Annotated[float, BeforeValidator(_two_places)] = 0
    priority: int = 0
    case_number: Optional[str] = None
    supports_secondary_family: bool = False
    in_arrears_12_weeks: bool = False

    @field_validator("amount")
    @classmethod
    def _not_negative(cls, v):
        if v is not None and v < 0:
            raise ValueError("A garnishment amount can't be negative.")
        return v


class GarnishmentOrderResponse(BaseModel):
    id: int
    employee_id: int
    garnishment_type: str
    calc_method: str
    amount: float = 0
    priority: int = 0
    case_number: Optional[str] = None
    supports_secondary_family: bool = False
    in_arrears_12_weeks: bool = False
    is_active: bool = True
    model_config = {"from_attributes": True}


# --- Gross-up --------------------------------------------------------------
class GrossUpRequest(StrictModel):
    employee_id: int
    target_net: float
    supplemental: bool = True  # gross-ups are typically bonuses


class GrossUpResponse(BaseModel):
    employee_id: int
    target_net: float
    gross: float
    net: float
    withholding: float
