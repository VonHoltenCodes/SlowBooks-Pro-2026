from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.common import StrictModel


class TaxMappingCreate(StrictModel):
    account_id: int
    tax_line: str


class TaxMappingResponse(BaseModel):
    id: int
    account_id: int
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    tax_line: str
    model_config = {"from_attributes": True}


# The company's own tax lines (#1574)

TaxLineKind = Literal["receipts", "returns", "cost", "income", "expense"]


class TaxLineCreate(StrictModel):
    code: str = Field(
        default="",
        max_length=10,
        description="The line number the report prints, such as 18 or 27b; "
        "may be empty.",
    )
    label: str = Field(..., max_length=120, description="The line's name.")
    kind: TaxLineKind = Field(
        ...,
        description="Which total the line adds to: receipts (gross receipts), "
        "returns (returns and allowances), cost (cost of goods sold), income "
        "(other income) or expense (expenses and deductions).",
    )


class TaxLineUpdate(StrictModel):
    code: Optional[str] = Field(default=None, max_length=10)
    label: Optional[str] = Field(default=None, max_length=120)
    kind: Optional[TaxLineKind] = None


class TaxLineOrder(StrictModel):
    keys: list[str] = Field(
        ..., description="Every line's key, in the new order.", max_length=500
    )


class TaxAccountPlacement(StrictModel):
    account_id: int
    line: Optional[str] = Field(
        default=None,
        max_length=10,
        description="The key of the line to put the account on; null for no "
        "tax line.",
    )
    use_default: bool = Field(
        default=False,
        description="True puts the account back on its default line; "
        "`line` is then ignored.",
    )


class TaxAccountPlacements(StrictModel):
    accounts: list[TaxAccountPlacement] = Field(..., max_length=5000)


class TaxStartOver(StrictModel):
    starting_set: str = Field(..., max_length=30)
    confirm: bool = Field(
        default=False,
        description="False answers what would happen and changes nothing; "
        "true starts the worksheet over.",
    )


class TaxReportWorksheet(StrictModel):
    worksheet: Optional[str] = Field(
        default=None,
        max_length=20,
        description="The worksheet the Tax Reports page draws (schedule_c, "
        "form_1065, form_1120, form_1120s or own); null follows the entity "
        "type.",
    )
