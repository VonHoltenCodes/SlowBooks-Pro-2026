from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Optional

from typing import Literal

from pydantic import model_validator, BaseModel, field_validator
from app.schemas.common import StrictModel

from app.models.accounts import AccountType, DetailType, detail_label

BankKind = Literal["bank", "credit_card"]


@lru_cache(maxsize=1)
def _nonprofit_only_accounts() -> dict:
    """{seeded name (casefolded): number} for the nonprofit accounts a
    business never uses: accounting.NONPROFIT_ACCOUNTS without Bad Debt
    Expense, which every chart has and a business writes off to as well."""
    from app.services.accounting import NONPROFIT_ACCOUNTS

    return {
        name.casefold(): number
        for number, name, _type in NONPROFIT_ACCOUNTS
        if name != "Bad Debt Expense"
    }


class AccountCreate(StrictModel):
    name: str
    account_number: Optional[str] = None
    account_type: AccountType
    parent_id: Optional[int] = None
    description: Optional[str] = None
    bank_kind: Optional[BankKind] = None
    # Omitted: the default for the type and bank kind (#390); a sub-account
    # takes its parent's.
    detail_type: Optional[DetailType] = None
    # The cost category a billable cost entered to this expense or cost of
    # goods sold account starts in (#1206).
    cost_category_id: Optional[int] = None
    # A bank account's next check number (#1911): digits alone, 1 to 9 of
    # them ("1051" or 1051). Only a bank account takes one. Left out or
    # null, it stays as it is.
    next_check_number: Optional[str] = None

    @field_validator("next_check_number", mode="before")
    @classmethod
    def next_check_number_digits(cls, v):
        from app.services.check_numbers import clean_next_number

        return None if v is None else str(clean_next_number(v))

    @field_validator("account_number")
    @classmethod
    def blank_account_number_to_none(cls, v):
        # account_number is unique; storing "" would collide across accounts
        return v.strip() or None if isinstance(v, str) else v


class AccountUpdate(StrictModel):
    name: Optional[str] = None
    account_number: Optional[str] = None
    account_type: Optional[AccountType] = None
    parent_id: Optional[int] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None
    bank_kind: Optional[BankKind] = None
    detail_type: Optional[DetailType] = None
    # The cost category a billable cost entered to this expense or cost of
    # goods sold account starts in (#1206).
    cost_category_id: Optional[int] = None
    # A bank account's next check number (#1911): digits alone, 1 to 9 of
    # them ("1051" or 1051). Only a bank account takes one. Left out or
    # null, it stays as it is.
    next_check_number: Optional[str] = None

    @field_validator("next_check_number", mode="before")
    @classmethod
    def next_check_number_digits(cls, v):
        from app.services.check_numbers import clean_next_number

        return None if v is None else str(clean_next_number(v))

    @field_validator("account_number")
    @classmethod
    def blank_account_number_to_none(cls, v):
        return v.strip() or None if isinstance(v, str) else v


class RetypedSubAccount(BaseModel):
    """A sub-account the PUT's cascade retyped (#416): named so an API client
    knows which ones changed with the parent."""

    id: int
    name: str
    account_number: Optional[str] = None
    from_detail_type: str
    to_detail_type: str


class AccountResponse(BaseModel):
    id: int
    name: str
    account_number: Optional[str]
    account_type: AccountType
    parent_id: Optional[int]
    description: Optional[str]
    is_active: bool
    is_system: bool
    bank_kind: Optional[str] = None
    # QuickBooks' fifteen types (#390), and the label the chart page and the
    # AI tools print, so neither keeps its own copy of the list.
    detail_type: Optional[str] = None
    detail_type_label: str = ""
    cost_category_id: Optional[int] = None
    # A bank account's next check number (#1911), as digits. GET
    # /api/accounts/{id} always says it for a bank account; the list says
    # it once it has been set or needed, null until then and for every
    # account that is not a bank account.
    next_check_number: Optional[str] = None
    # The sub-accounts a PUT's detail-type cascade retyped (#416); None on
    # every response but that PUT, so a client can name what changed.
    retyped_sub_accounts: Optional[list[RetypedSubAccount]] = None
    # Issue #122: the posting code finds these by number, so the number and
    # the type cannot change (PUT refuses with 400). The UI reads this rather
    # than keeping its own copy of the registry, which would drift.
    is_control: bool = False
    control_purpose: Optional[str] = None
    # An account only a nonprofit posts to (net assets, in-kind gifts). Every
    # new company's chart carries 4400 In-Kind Contributions, so a business's
    # item form offered it as an income account (W-L13); the pickers leave
    # these out for a business. The account itself stays in the chart.
    nonprofit_only: bool = False
    balance: Decimal
    created_at: datetime

    @field_validator("next_check_number", mode="before")
    @classmethod
    def next_check_number_as_digits(cls, v):
        return None if v is None else str(v)

    @field_validator("balance", mode="before")
    @classmethod
    def null_balance_to_zero(cls, v):
        # legacy/imported rows can carry NULL balances; don't 500 on read
        return Decimal("0") if v is None else v

    @model_validator(mode="after")
    def label_detail_type(self):
        if self.detail_type and not self.detail_type_label:
            self.detail_type_label = detail_label(self.detail_type)
        return self

    @model_validator(mode="after")
    def mark_control_account(self):
        """Derived from the number, so it can never drift from the registry
        the posting code and the route guard actually read (issue #122).
        The model does not know the company type, so it reads the registry
        names alone, plus the software's own 2010 under any name (is_system,
        #1369); the accounts routes also flag a nonprofit's 2010 under its
        other name (control_accounts.ON_DEMAND_ALSO). It only ever sets
        the flag, so that survives the response's second validation."""
        from app.services import control_accounts

        if control_accounts.is_control_account(self):
            self.is_control = True
            if self.control_purpose is None:
                # The route may already have said it in the company's
                # words; response validation runs this again and must
                # not put the business words back.
                _name, purpose = control_accounts.describe(self.account_number)
                self.control_purpose = purpose
        return self

    @model_validator(mode="after")
    def mark_nonprofit_only(self):
        """Matched on the name the nonprofit setup gives the account as well
        as its number, so a business that renamed 4400 to something of its
        own — or imported a chart with its own 4400 — is never hidden."""
        seeded = _nonprofit_only_accounts().get(" ".join(self.name.split()).casefold())
        if seeded and self.account_number in (None, seeded):
            self.nonprofit_only = True
        return self

    updated_at: datetime

    model_config = {"from_attributes": True}
