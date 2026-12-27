from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import AfterValidator, BaseModel, Field, StrictBool, StringConstraints

from app.schemas.common import StrictModel


def _percent(value: Optional[Decimal]) -> Optional[Decimal]:
    if value is None:
        return value
    if not value.is_finite() or value < 0 or value > Decimal("999.9999"):
        raise ValueError("The markup is a percent from 0 to 999.9999.")
    if value != value.quantize(Decimal("0.0001")):
        raise ValueError("The markup has at most four decimal places.")
    return value


CategoryName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Percent = Annotated[Decimal, AfterValidator(_percent)]
Posting = Literal["item", "cost_account", "income_account"]
SortOrder = Annotated[int, Field(ge=0, le=9999)]


class CostCategoryCreate(StrictModel):
    name: CategoryName = Field(description="Also the heading on the invoice.")
    sort_order: Optional[SortOrder] = Field(
        None, description="Its place among the categories; left out, the last."
    )
    markup_pct: Percent = Field(
        Decimal("0"), description="The markup a cost picked in it starts with."
    )
    markup_own_line: StrictBool = True
    markup_account_id: Optional[int] = Field(
        None,
        description="The income account markup posts to; null, with the "
        "item's account (or the category's income account when its costs "
        "post there).",
    )
    posting: Posting = Field(
        "item",
        description="Where a billed cost posts: item, to the account of the "
        "item its line is on, as any line; cost_account, back to the account "
        "the cost was entered to; income_account, to income_account_id.",
    )
    income_account_id: Optional[int] = None
    is_active: StrictBool = True


class CostCategoryUpdate(StrictModel):
    name: Optional[CategoryName] = None
    sort_order: Optional[SortOrder] = None
    markup_pct: Optional[Percent] = None
    markup_own_line: Optional[StrictBool] = None
    markup_account_id: Optional[int] = None
    posting: Optional[Posting] = None
    income_account_id: Optional[int] = None
    is_active: Optional[StrictBool] = None


class CostCategoryResponse(BaseModel):
    id: int
    name: str
    sort_order: int
    markup_pct: Decimal
    markup_own_line: bool
    markup_account_id: Optional[int] = None
    markup_account_name: Optional[str] = None
    posting: str
    income_account_id: Optional[int] = None
    income_account_name: Optional[str] = None
    is_active: bool
    in_use: bool = Field(
        False,
        description="An invoice line, an item or an account names it, so it "
        "can be made inactive but not deleted.",
    )

    model_config = {"from_attributes": True}
