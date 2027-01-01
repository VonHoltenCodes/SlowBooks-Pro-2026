import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Optional

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
)

from app.schemas.common import (
    BlankableEmail,
    NonBlankName,
    StrictModel,
    _blank_to_none,
    whole_cents,
)


def _check_credit_limit(value):
    """A credit limit is an amount the customer may owe; below zero it
    means nothing (explore 2.17.3, W-L4: −500 was accepted)."""
    if value is not None and value < 0:
        raise ValueError(
            "A credit limit can't be negative. Leave it blank for no limit."
        )
    return value


CreditLimit = Annotated[
    Optional[Decimal],
    BeforeValidator(whole_cents("A credit limit")),
    AfterValidator(_check_credit_limit),
]


def _check_stripe_customer(value):
    if value and not re.fullmatch(r"cus_[A-Za-z0-9]+", value):
        raise ValueError("A Stripe customer id starts with cus_.")
    return value


StripeCustomerId = Annotated[
    Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]],
    BeforeValidator(_blank_to_none),
    AfterValidator(_check_stripe_customer),
]


# ---------------------------------------------------------------------------
# Contacts (#1231): the people at a customer or a vendor
# ---------------------------------------------------------------------------


def _blankable(limit: int):
    """A short text field a form posts as "" when it is left empty: blank
    is absent, anything else is kept trimmed, within the column's width."""
    return Annotated[
        Optional[
            Annotated[str, StringConstraints(strip_whitespace=True, max_length=limit)]
        ],
        BeforeValidator(_blank_to_none),
    ]


_ContactName = _blankable(100)
_ContactPhone = _blankable(50)


class VendorContactCreate(StrictModel):
    """A person at a vendor. One of first name, last name and title is
    needed: a contact may be a desk ("Accounts Payable") and not a person.
    The ``receives_`` flags say which documents the contact receives, as on
    a customer's contact; a contact needs an email to receive any."""

    first_name: _ContactName = None
    last_name: _ContactName = None
    title: _ContactName = None
    email: BlankableEmail = None
    phone: _ContactPhone = None
    mobile: _ContactPhone = None
    notes: Optional[str] = None
    # the one contact marked first among the others; marking one clears
    # the mark on the rest
    is_primary: bool = False
    receives_invoices: bool = False
    receives_statements: bool = False
    receives_reminders: bool = False


class CustomerContactCreate(VendorContactCreate):
    """A person at a customer, with which emailed documents the person is
    copied on: invoices and estimates, statements, and payment reminders
    and collection letters. A contact needs an email to receive any."""


class VendorContactUpdate(StrictModel):
    first_name: _ContactName = None
    last_name: _ContactName = None
    title: _ContactName = None
    email: BlankableEmail = None
    phone: _ContactPhone = None
    mobile: _ContactPhone = None
    notes: Optional[str] = None
    is_primary: Optional[bool] = None
    # false keeps the contact, shown as inactive, and stops every email to it
    is_active: Optional[bool] = None
    receives_invoices: Optional[bool] = None
    receives_statements: Optional[bool] = None
    receives_reminders: Optional[bool] = None


class CustomerContactUpdate(VendorContactUpdate):
    """A customer's contact changes the same fields as a vendor's."""


class ContactResponse(BaseModel):
    """A contact as the contact routes and the customer and vendor
    responses answer it. ``display_name`` is the person's name, or the
    title of a contact with no name. The ``receives_`` flags say which
    documents the contact receives."""

    id: int
    customer_id: Optional[int] = None
    vendor_id: Optional[int] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    title: Optional[str] = None
    display_name: str = ""
    email: Optional[str] = None
    phone: Optional[str] = None
    mobile: Optional[str] = None
    notes: Optional[str] = None
    is_primary: bool = False
    receives_invoices: bool = False
    receives_statements: bool = False
    receives_reminders: bool = False
    is_active: bool = True

    model_config = {"from_attributes": True}


class SendToResponse(BaseModel):
    """Who an emailed document goes to by default: ``to`` is the
    customer's own email, or the first contact that receives the document
    when the customer has none (null when nobody does); ``cc`` is the
    other contacts that receive it."""

    to: Optional[str] = None
    cc: list[str] = []


# Field lengths below mirror the VARCHAR(n) widths on the Customer model.
# Without them nothing validates length at the edge and the database is the
# only check — which the two supported backends answer differently: Postgres
# raises StringDataRightTruncation (surfacing as an opaque HTTP 500) while
# SQLite ignores VARCHAR(n) and stores the oversized value, so a desktop
# company file can hold data that cannot be imported into a Postgres/Server
# Edition deployment. Validating here makes both backends return one 422.
class CustomerCreate(StrictModel):
    name: NonBlankName
    company: Optional[str] = Field(None, max_length=200)
    email: BlankableEmail = None
    phone: Optional[str] = Field(None, max_length=50)
    mobile: Optional[str] = Field(None, max_length=50)
    fax: Optional[str] = Field(None, max_length=50)
    website: Optional[str] = Field(None, max_length=200)
    bill_address1: Optional[str] = Field(None, max_length=200)
    bill_address2: Optional[str] = Field(None, max_length=200)
    bill_city: Optional[str] = Field(None, max_length=100)
    bill_state: Optional[str] = Field(None, max_length=50)
    bill_zip: Optional[str] = Field(None, max_length=20)
    bill_country: str = Field("US", max_length=100)
    ship_address1: Optional[str] = Field(None, max_length=200)
    ship_address2: Optional[str] = Field(None, max_length=200)
    ship_city: Optional[str] = Field(None, max_length=100)
    ship_state: Optional[str] = Field(None, max_length=50)
    ship_zip: Optional[str] = Field(None, max_length=20)
    ship_country: str = Field("US", max_length=100)
    # None = the company's default terms (Settings); see create_customer.
    terms: Optional[str] = Field(None, max_length=50)
    credit_limit: CreditLimit = None
    tax_id: Optional[str] = Field(None, max_length=50)
    is_taxable: bool = True
    notes: Optional[str] = None
    # Nonprofit donor record
    donor_type: Optional[str] = Field(None, max_length=20)
    salutation: Optional[str] = Field(None, max_length=100)
    send_year_end_statement: bool = True
    # Sub-customer (#638): the customer this one sits under, one level
    # deep; bill_with_parent puts its invoices on the parent's A/R.
    parent_customer_id: Optional[int] = None
    bill_with_parent: bool = False
    invoice_reminders_enabled: bool = True
    monthly_statement: bool = False
    # this customer in the company's own Stripe account (#1692)
    stripe_customer_id: StripeCustomerId = None


class CustomerUpdate(StrictModel):
    name: Optional[NonBlankName] = None
    company: Optional[str] = Field(None, max_length=200)
    email: BlankableEmail = None
    phone: Optional[str] = Field(None, max_length=50)
    mobile: Optional[str] = Field(None, max_length=50)
    fax: Optional[str] = Field(None, max_length=50)
    website: Optional[str] = Field(None, max_length=200)
    bill_address1: Optional[str] = Field(None, max_length=200)
    bill_address2: Optional[str] = Field(None, max_length=200)
    bill_city: Optional[str] = Field(None, max_length=100)
    bill_state: Optional[str] = Field(None, max_length=50)
    bill_zip: Optional[str] = Field(None, max_length=20)
    bill_country: Optional[str] = Field(None, max_length=100)
    ship_address1: Optional[str] = Field(None, max_length=200)
    ship_address2: Optional[str] = Field(None, max_length=200)
    ship_city: Optional[str] = Field(None, max_length=100)
    ship_state: Optional[str] = Field(None, max_length=50)
    ship_zip: Optional[str] = Field(None, max_length=20)
    ship_country: Optional[str] = Field(None, max_length=100)
    terms: Optional[str] = Field(None, max_length=50)
    credit_limit: CreditLimit = None
    tax_id: Optional[str] = Field(None, max_length=50)
    is_taxable: Optional[bool] = None
    notes: Optional[str] = None
    # Nonprofit donor record
    donor_type: Optional[str] = Field(None, max_length=20)
    salutation: Optional[str] = Field(None, max_length=100)
    send_year_end_statement: Optional[bool] = None
    invoice_reminders_enabled: Optional[bool] = None
    monthly_statement: Optional[bool] = None
    # this customer in the company's own Stripe account (#1692)
    stripe_customer_id: StripeCustomerId = None
    is_active: Optional[bool] = None
    parent_customer_id: Optional[int] = None
    bill_with_parent: Optional[bool] = None


class CustomerResponse(BaseModel):
    """A customer as every customer endpoint answers it. Three balances,
    each in home dollars, summed from the open documents (the stored
    Customer.balance column is never written; services/contact_balances):

    * ``balance`` is what the customer's own open documents leave: its
      invoices, net of the credit memos and unapplied payments it holds.
    * ``billed_balance`` is what sits on the customer's A/R: its own
      balance plus that of the sub-customers billed with it, the figure
      its A/R Aging row shows and what a property owes for its tenants.
      The same as ``balance`` for a customer with no sub-customer billed
      with it (2.31.1 gate, W-61).
    * ``rollup_balance`` is set on a parent only: its own balance plus
      every sub-customer's, billed with it or not, what the property has
      open altogether (its page's roll-up). None otherwise.
    * ``balance_today`` is ``billed_balance`` without the documents dated
      after today, the figure the A/R Aging and a statement of today show.
      Set where one customer is read, None on a list (#1843).
    """

    id: int
    name: str
    company: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    mobile: Optional[str]
    fax: Optional[str]
    website: Optional[str]
    bill_address1: Optional[str]
    bill_address2: Optional[str]
    bill_city: Optional[str]
    bill_state: Optional[str]
    bill_zip: Optional[str]
    bill_country: Optional[str]
    ship_address1: Optional[str]
    ship_address2: Optional[str]
    ship_city: Optional[str]
    ship_state: Optional[str]
    ship_zip: Optional[str]
    ship_country: Optional[str]
    terms: Optional[str]
    credit_limit: Optional[Decimal]
    tax_id: Optional[str]
    is_taxable: bool
    notes: Optional[str]
    is_active: bool
    balance: Decimal
    created_at: datetime
    updated_at: datetime

    donor_type: Optional[str] = None
    salutation: Optional[str] = None
    send_year_end_statement: bool = True
    invoice_reminders_enabled: bool = True
    monthly_statement: bool = False
    # this customer in the company's own Stripe account (#1692)
    stripe_customer_id: Optional[str] = None

    # Sub-customers (#638). full_name is "Parent: Sub" for a sub-customer
    # (the pickers' spelling) and the name itself otherwise; parent_name
    # is set on a sub; sub_count on a parent. The three balances are
    # told apart in the class docstring.
    parent_customer_id: Optional[int] = None
    parent_name: Optional[str] = None
    bill_with_parent: bool = False
    full_name: str = ""
    sub_count: int = 0
    billed_balance: Decimal = Decimal("0")
    rollup_balance: Optional[Decimal] = None
    balance_today: Optional[Decimal] = None
    # the people at the customer (#1231), inactive ones too, the primary
    # contact first
    contacts: list[ContactResponse] = []

    # What an edit sends back in If-Match so a save against a record someone
    # else changed is refused (#1949).
    version: Optional[str] = None

    model_config = {"from_attributes": True}


class VendorCreate(StrictModel):
    name: NonBlankName
    company: Optional[str] = Field(None, max_length=200)
    email: BlankableEmail = None
    phone: Optional[str] = Field(None, max_length=50)
    fax: Optional[str] = Field(None, max_length=50)
    website: Optional[str] = Field(None, max_length=200)
    address1: Optional[str] = Field(None, max_length=200)
    address2: Optional[str] = Field(None, max_length=200)
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=50)
    zip: Optional[str] = Field(None, max_length=20)
    country: str = Field("US", max_length=100)
    terms: str = Field("Net 30", max_length=50)
    tax_id: Optional[str] = Field(None, max_length=50)
    account_number: Optional[str] = Field(None, max_length=50)
    default_expense_account_id: Optional[int] = None
    is_1099_vendor: bool = False
    vendor_1099_type: Optional[str] = Field(None, max_length=10)
    vendor_1099_misc_box: Optional[str] = Field(None, max_length=2)
    # The W-9 the 1099-NEC prints "on file: Yes/No" for; nothing could set
    # it until 2.22.2 (#257), so every form said No.
    w9_on_file: bool = False
    # Construction mode (#431): "sub" marks a subcontractor, with its trade
    # license and certificate of insurance. Blank on an ordinary vendor;
    # "sub" is the only value for now.
    vendor_type: Optional[Literal["sub"]] = None
    license_number: Optional[str] = Field(None, max_length=100)
    coi_carrier: Optional[str] = Field(None, max_length=200)
    coi_policy_number: Optional[str] = Field(None, max_length=100)
    coi_expires: Optional[date] = None
    notes: Optional[str] = None
    # The vendor form's "Bank feed: lines from this payee post to <the
    # default expense account>" (#493): true makes or updates the vendor's
    # bank rule, false turns it off, left out leaves it as it is. Not a
    # vendor column, so never part of model_dump().
    bank_feed_rule: Optional[bool] = Field(None, exclude=True)


class VendorUpdate(StrictModel):
    name: Optional[NonBlankName] = None
    company: Optional[str] = Field(None, max_length=200)
    email: BlankableEmail = None
    phone: Optional[str] = Field(None, max_length=50)
    fax: Optional[str] = Field(None, max_length=50)
    website: Optional[str] = Field(None, max_length=200)
    address1: Optional[str] = Field(None, max_length=200)
    address2: Optional[str] = Field(None, max_length=200)
    city: Optional[str] = Field(None, max_length=100)
    state: Optional[str] = Field(None, max_length=50)
    zip: Optional[str] = Field(None, max_length=20)
    country: Optional[str] = Field(None, max_length=100)
    terms: Optional[str] = Field(None, max_length=50)
    tax_id: Optional[str] = Field(None, max_length=50)
    account_number: Optional[str] = Field(None, max_length=50)
    default_expense_account_id: Optional[int] = None
    is_1099_vendor: Optional[bool] = None
    vendor_1099_type: Optional[str] = Field(None, max_length=10)
    vendor_1099_misc_box: Optional[str] = Field(None, max_length=2)
    w9_on_file: Optional[bool] = None
    vendor_type: Optional[Literal["sub"]] = None
    license_number: Optional[str] = Field(None, max_length=100)
    coi_carrier: Optional[str] = Field(None, max_length=200)
    coi_policy_number: Optional[str] = Field(None, max_length=100)
    coi_expires: Optional[date] = None
    notes: Optional[str] = None
    is_active: Optional[bool] = None
    # The vendor form's "Bank feed: lines from this payee post to <the
    # default expense account>" (#493): true makes or updates the vendor's
    # bank rule, false turns it off, left out leaves it as it is. Not a
    # vendor column, so never part of model_dump().
    bank_feed_rule: Optional[bool] = Field(None, exclude=True)


class VendorComplianceUpdate(StrictModel):
    """A vendor's paperwork facts, and nothing else of the vendor: the W-9,
    the trade license and the certificate of insurance. A field left out
    stays as it is; the license and certificate fields take null to clear."""

    w9_on_file: Optional[bool] = None
    license_number: Optional[str] = Field(None, max_length=100)
    coi_carrier: Optional[str] = Field(None, max_length=200)
    coi_policy_number: Optional[str] = Field(None, max_length=100)
    coi_expires: Optional[date] = None


class VendorComplianceResponse(BaseModel):
    """What a program that tracks subcontractor paperwork reads: who the
    vendor is and the paperwork facts. Never the tax ID, the account
    number, an address, a balance or the notes."""

    id: int
    name: str
    is_active: bool
    # "sub" on a subcontractor: the license and certificate fields are a
    # subcontractor's, and blank on any other vendor
    vendor_type: Optional[str] = None
    w9_on_file: bool = False
    license_number: Optional[str] = None
    coi_carrier: Optional[str] = None
    coi_policy_number: Optional[str] = None
    coi_expires: Optional[date] = None

    model_config = {"from_attributes": True}


class VendorResponse(BaseModel):
    id: int
    name: str
    company: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    fax: Optional[str]
    website: Optional[str]
    address1: Optional[str]
    address2: Optional[str]
    city: Optional[str]
    state: Optional[str]
    zip: Optional[str]
    country: Optional[str]
    terms: Optional[str]
    tax_id: Optional[str]
    account_number: Optional[str]
    default_expense_account_id: Optional[int] = None
    is_1099_vendor: bool = False
    vendor_1099_type: Optional[str] = None
    vendor_1099_misc_box: Optional[str] = None
    w9_on_file: bool = False
    vendor_type: Optional[str] = None
    license_number: Optional[str] = None
    coi_carrier: Optional[str] = None
    coi_policy_number: Optional[str] = None
    coi_expires: Optional[date] = None
    notes: Optional[str]
    is_active: bool
    balance: Decimal
    # the balance without the documents dated after today, the A/P Aging's
    # figure; set where one vendor is read, None on a list (#1843)
    balance_today: Optional[Decimal] = None
    created_at: datetime
    updated_at: datetime
    # the vendor's active bank rule, if it has one (#493)
    bank_feed_rule: bool = False
    bank_rule_id: Optional[int] = None
    # the people at the vendor (#1231), inactive ones too, the primary
    # contact first
    contacts: list[ContactResponse] = []

    # What an edit sends back in If-Match so a save against a record someone
    # else changed is refused (#1949).
    version: Optional[str] = None

    model_config = {"from_attributes": True}
