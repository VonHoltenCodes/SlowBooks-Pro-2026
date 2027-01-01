from datetime import date as dt_date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Optional

from pydantic import (
    BaseModel,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
    field_serializer,
)

from app.models.invoices import InvoiceStatus
from app.schemas.common import (
    AmountOut,
    StrictModel,
    NewTaxRate,
    TaxRate,
    TaxRateOut,
    check_line_fits,
    check_line_size,
    check_lines_fit,
    clean_line_cost_type,
    validate_non_negative_line,
    quantity_text,
)
from app.schemas.attachments import PendingAttachmentIds


def _rate_json(value) -> str:
    """A unit price as the API writes it: two places as before ("12.50"),
    up to four when it has them ("0.045"). Sales line rates are stored to
    four places now, and "12.5000" on every line would be noise."""
    d = Decimal(str(value))
    if d == d.quantize(Decimal("0.01")):
        return f"{d:.2f}"
    return format(d.normalize(), "f")


# A sales line's unit price in a response.
RateOut = Annotated[
    Decimal, PlainSerializer(_rate_json, return_type=str, when_used="json")
]


class DiscountTaken(BaseModel):
    """The early-payment discount already taken on a document (#664): the
    amount and the number of the credit memo (invoice) or vendor credit
    (bill) that is it. Shown in place of the offer once it is spent."""

    amount: Decimal
    number: str


class BilledCostIn(StrictModel):
    """Bill job costs (#1206): one cost an invoice line bills to the job's
    customer, or part of one."""

    bill_line_id: Optional[int] = Field(
        None,
        description="The cost when it is a line of a bill: the id the "
        "unbilled costs list gives. Exactly one of bill_line_id and "
        "transaction_line_id is sent.",
    )
    transaction_line_id: Optional[int] = Field(
        None,
        description="The cost when it is a line of an expense or a "
        "card charge: the id the unbilled costs list gives.",
    )
    amount: Decimal = Field(
        description="How much of the cost this line bills, at cost (before "
        "any markup), in dollars and cents: more than 0, and no more than "
        "the cost has left to bill. Less than the whole bills the cost in "
        "part and leaves the rest to bill later.",
    )
    markup_pct: Decimal = Field(
        Decimal("0"),
        description="The markup the cost was billed at, a percent (10 is "
        "10%), kept for the record. The line's own rate is what is "
        "charged: nothing is added to it from this figure.",
    )

    @model_validator(mode="after")
    def _one_cost(self):
        if (self.bill_line_id is None) == (self.transaction_line_id is None):
            raise ValueError(
                "A billed cost names exactly one cost: send bill_line_id "
                "or transaction_line_id, not both and not neither."
            )
        if not self.amount.is_finite() or self.amount <= 0:
            raise ValueError(
                "A billed cost's amount must be more than 0: it is how "
                "much of the cost this line bills."
            )
        if self.amount != self.amount.quantize(Decimal("0.01")):
            raise ValueError(
                "A billed cost's amount is in dollars and cents: at most "
                "two decimal places."
            )
        if self.amount >= Decimal("10000000000000"):
            raise ValueError("A billed cost's amount is too large.")
        if (
            not self.markup_pct.is_finite()
            or self.markup_pct < 0
            or self.markup_pct > Decimal("999.9999")
        ):
            raise ValueError("markup_pct is a percent from 0 to 999.9999.")
        return self


class BilledCostOut(BaseModel):
    bill_line_id: Optional[int] = None
    transaction_line_id: Optional[int] = None
    amount: Decimal
    markup_pct: Decimal = Decimal("0")

    model_config = {"from_attributes": True}


BILLED_COSTS_DESCRIPTION = (
    "Bill job costs (#1206): the job costs this line bills to the customer, "
    "each a bill line, an expense line or a card charge marked billable on "
    "one of this customer's jobs (GET /api/jobs/{job_id}/unbilled-costs lists them). "
    "The line is put on the cost's job. Saving records each cost as billed "
    "for the amount given, so it is not offered again past what is left; "
    "nothing is posted for it beyond the line itself. On an edit that sends "
    "lines, send each line's billed_costs back as the invoice returned "
    "them: a line sent without them lets its costs go, to be billed again."
)


class InvoiceLineCreate(StrictModel):
    item_id: Optional[int] = Field(
        None,
        description="The item sold. A discount is a line on an item whose "
        "allows_negative_price is true (is_discount on the item's response, "
        '"Discount or concession" on its form), with a negative rate.',
    )
    description: Optional[str] = None
    quantity: Decimal = Decimal("1")
    rate: Decimal = Field(
        Decimal("0"),
        description="The unit price. Negative only for a discount, on an "
        "item whose allows_negative_price is true (send quantity 1 and "
        "rate -10.00 for $10.00 off); refused on any other item or on a "
        "line with no item. The discounts may not come to more than the "
        "other lines, and with a tax rate a taxable discount may not be "
        "more than the taxable lines. A refund or a return belongs on a "
        "credit memo, not a negative line.",
    )
    amount: Decimal = Decimal("0")
    class_name: Optional[str] = None
    job_id: Optional[int] = None
    class_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    # The revenue's cost type (#1055): one item split on the invoice per
    # cost code and type. Blank takes the cost code's own type; the income
    # account is the item's either way.
    cost_type: Optional[str] = None
    # None = default from the item (its taxable flag) and the customer
    is_taxable: Optional[bool] = None
    line_order: int = 0
    billed_costs: Optional[list[BilledCostIn]] = Field(
        None, description=BILLED_COSTS_DESCRIPTION
    )
    cost_category_id: Optional[int] = Field(
        None,
        description="The cost category the line is in (GET "
        "/api/cost-categories, #1206). It prints under the category's "
        "heading, and a cost it bills posts as the category says. null is "
        "none. Left out, a line sent back on an edit keeps its category, "
        "and a new line takes the one its costs or its item start in.",
    )
    is_category_markup: Optional[bool] = Field(
        None,
        description="true when the line is the category's markup on a line "
        "of its own: it prints after the category's subtotal and posts to "
        "the category's markup account. It bills no cost itself.",
    )

    _cost_type = field_validator("cost_type")(clean_line_cost_type)

    @model_validator(mode="after")
    def _check_non_negative(self):
        # A negative price is a discount; whether this line may carry one
        # depends on its item and on the invoice it is on, which the route
        # decides (routes/invoices/helpers.py, refuse_negative_lines).
        # each figure to its own column first (#782), then the product (W-145)
        check_line_size(self.quantity, self.rate)
        check_line_fits(self.quantity, self.rate)
        validate_non_negative_line(self.quantity, None)
        return self


class InvoiceLineResponse(BaseModel):
    id: int
    item_id: Optional[int]
    description: Optional[str]
    quantity: Decimal
    rate: RateOut
    amount: Decimal
    class_name: Optional[str]
    item_name: Optional[str] = Field(
        None,
        description="The line's item by name, whether or not the item is "
        "active now (GET /invoices/{id} only; empty in lists).",
    )
    item_code: Optional[str] = Field(
        None,
        description="The line's item's short code, if it has one "
        "(GET /invoices/{id} only).",
    )
    job_id: Optional[int] = None
    class_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    cost_type: Optional[str] = None
    is_taxable: bool = True
    line_order: int
    cost_category_id: Optional[int] = None
    cost_category_name: Optional[str] = Field(
        None,
        description="The heading the line prints under: its cost category's "
        "name when the line was saved (#1206).",
    )
    is_category_markup: bool = False
    billed_costs: list[BilledCostOut] = Field(
        default_factory=list,
        description="Bill job costs (#1206): the job costs this line bills, "
        "to send back with the line on an edit.",
    )

    model_config = {"from_attributes": True}

    @field_serializer("quantity")
    def _quantity(self, value):
        return quantity_text(value)


NO_ONLINE_PAYMENT_DESCRIPTION = (
    "No online payment (#1295): true keeps the invoice off online payment. "
    "It has no pay token and no public pay link (the payment-link endpoints "
    "answer 404 for it), and its emails and PDFs carry no Pay Online link. "
    "A payment entered in the app or through POST /api/payments applies to "
    "it by its invoice id as usual. False (the default) is an ordinary "
    "invoice; turned off again, the invoice gets a new link."
)


NEW_STATUS_DESCRIPTION = (
    'Left out (or "open"), the invoice is posted to the books as it is saved, '
    'as always. "draft" saves it without posting: it takes its number, and '
    "nothing is owed, no income, tax, stock or job cost moves, and it can be "
    "edited or deleted until POST /api/invoices/{invoice_id}/post posts it on "
    "its own date. The other statuses come from what happens to the invoice "
    "and are not taken here."
)


class InvoiceCreate(StrictModel):
    customer_id: int
    date: dt_date
    due_date: Optional[dt_date] = None
    terms: str = "Net 30"
    # An explicit pick of a list entry (#664): tie the invoice to it even
    # when its terms text is the entry's own name. 1..2**63-1, so a huge id
    # is a 422, not an OverflowError at the query (#665).
    payment_term_id: Optional[int] = Field(None, ge=1, le=9223372036854775807)
    po_number: Optional[str] = None
    # The customer's contact this invoice is addressed to ("Attn:", #1231).
    contact_id: Optional[int] = None
    bill_address1: Optional[str] = None
    bill_address2: Optional[str] = None
    bill_city: Optional[str] = None
    bill_state: Optional[str] = None
    bill_zip: Optional[str] = None
    ship_address1: Optional[str] = None
    ship_address2: Optional[str] = None
    ship_city: Optional[str] = None
    ship_state: Optional[str] = None
    ship_zip: Optional[str] = None
    # The Ship To's country; left out, the customer's ship country, as a
    # ship street left out is the customer's (2.31.1 gate, round 3).
    ship_to_country: Optional[str] = Field(None, max_length=100)
    status: Optional[InvoiceStatus] = Field(None, description=NEW_STATUS_DESCRIPTION)
    tax_rate: NewTaxRate = None
    notes: Optional[str] = None
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    tax_exempt: Optional[bool] = Field(
        None,
        description="The document's Tax exempt switch (#864): true untaxes "
        "every line. Left out, a new one starts as its job is, else its "
        "customer, and an edit keeps what it had. A non-taxable customer's "
        "document is always exempt.",
    )
    currency: Optional[str] = None
    exchange_rate: Optional[Decimal] = None
    lines: list[InvoiceLineCreate] = []
    # Nonprofit: pledge face; goods/services the donor received (gala dinner)
    is_pledge: bool = False
    no_online_payment: bool = Field(False, description=NO_ONLINE_PAYMENT_DESCRIPTION)
    fair_value_amount: Optional[Decimal] = None
    fair_value_description: Optional[str] = Field(None, max_length=200)
    # An invoice that adds up to $0.00 (no-charge warranty work) is saved
    # only when this says so; otherwise it is refused with 409 "zero_total".
    allow_zero_total: bool = False
    # An invoice that takes the customer past their credit limit is saved
    # only with this; otherwise 409 "credit_limit" (#256).
    allow_over_credit_limit: bool = False
    # Files attached on the form before this first save (#881, as #796):
    # the ids POST /api/attachments/pending gave.
    pending_attachments: PendingAttachmentIds = []

    @field_validator("status")
    @classmethod
    def _draft_or_open(cls, v):
        if v not in (None, InvoiceStatus.DRAFT, InvoiceStatus.OPEN):
            raise ValueError(
                'a new invoice\'s status is "draft" (saved, not posted) or left '
                "out (posted)"
            )
        return v

    @field_validator("lines")
    @classmethod
    def _require_lines(cls, v):
        if not v:
            raise ValueError("invoice must have at least one line")
        check_lines_fit(v)
        return v


class InvoiceUpdate(StrictModel):
    customer_id: Optional[int] = None
    date: Optional[dt_date] = None
    due_date: Optional[dt_date] = None
    terms: Optional[str] = None
    # An explicit pick of a list entry (#664), so a legacy document whose
    # text is the entry's own name can finally be tied to it. 1..2**63-1.
    payment_term_id: Optional[int] = Field(None, ge=1, le=9223372036854775807)
    po_number: Optional[str] = None
    # The customer's contact this invoice is addressed to ("Attn:", #1231);
    # null clears it.
    contact_id: Optional[int] = None
    # The addresses (2.31.1 gate, W-72): sent, they correct the invoice's
    # Bill To street or its Ship To, the Ship To's country with it (round
    # 3), and nothing else of the Bill To (the name and country stay the
    # ones it was billed with). An edit that moves the invoice to another
    # customer takes that customer's, the payer's Bill To whole as create
    # does and the customer's Ship To, and a part sent with it wins over
    # the one copied: "" (or null) blanks that part. Left out, an edit
    # keeps what is stored, and a move copies it.
    bill_address1: Optional[str] = Field(None, max_length=200)
    bill_address2: Optional[str] = Field(None, max_length=200)
    bill_city: Optional[str] = Field(None, max_length=100)
    bill_state: Optional[str] = Field(None, max_length=50)
    bill_zip: Optional[str] = Field(None, max_length=20)
    ship_address1: Optional[str] = Field(None, max_length=200)
    ship_address2: Optional[str] = Field(None, max_length=200)
    ship_city: Optional[str] = Field(None, max_length=100)
    ship_state: Optional[str] = Field(None, max_length=50)
    ship_zip: Optional[str] = Field(None, max_length=20)
    ship_to_country: Optional[str] = Field(None, max_length=100)
    status: Optional[InvoiceStatus] = None
    tax_rate: Optional[TaxRate] = None
    notes: Optional[str] = None
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    tax_exempt: Optional[bool] = None
    currency: Optional[str] = None
    exchange_rate: Optional[Decimal] = None
    is_pledge: Optional[bool] = None
    no_online_payment: Optional[bool] = Field(
        None, description=NO_ONLINE_PAYMENT_DESCRIPTION
    )
    fair_value_amount: Optional[Decimal] = None
    fair_value_description: Optional[str] = Field(None, max_length=200)
    lines: Optional[list[InvoiceLineCreate]] = None
    # As on create: an edit that leaves the invoice at $0.00 needs this.
    allow_zero_total: bool = False
    allow_over_credit_limit: bool = False
    release_billed_costs: bool = Field(
        False,
        description="Bill job costs (#1206): an edit that sends lines for "
        "an invoice that bills job costs, with no line carrying "
        "billed_costs, is refused (409, code billed_costs_missing) so the "
        "costs are never let go by accident. True says that is meant: "
        "every job cost comes off the invoice, free to bill again.",
    )

    @field_validator("lines")
    @classmethod
    def _lines_fit(cls, v):
        if v:
            check_lines_fit(v)
        return v


class ZeroTotalConfirmation(StrictModel):
    """The optional body of Duplicate and of an estimate's Convert: a copy
    that adds up to $0.00 is made only with ``allow_zero_total: true``, and
    one that takes the payer past their credit limit only with
    ``allow_over_credit_limit: true`` (#256; Duplicate since the 2.31.1
    gate, W-79)."""

    allow_zero_total: bool = False
    allow_over_credit_limit: bool = False


class RetainageLine(BaseModel):
    """A row a pay application's invoice with no lines prints in place of an
    empty table: a retainage release, reduction or hold (#815)."""

    description: str
    amount: Decimal


class LinkedPurchaseOrder(BaseModel):
    """A purchase order that fills the invoice (#986): a plain reference."""

    id: int
    po_number: str
    vendor_name: Optional[str] = None
    status: str
    total: Decimal = Decimal("0")


class AppliedMoney(BaseModel):
    """A payment, credit memo, write-off or early-payment discount applied
    to an invoice (#1653): enough for the view to link to the document. A
    payment the bank returned (#1841) has a second row, kind "returned", with
    its amount less than zero."""

    kind: str
    id: int
    number: Optional[str] = None
    customer_id: Optional[int] = None
    customer_name: Optional[str] = None
    date: Optional[dt_date] = None
    amount: Decimal = Decimal("0")


class InvoiceResponse(BaseModel):
    id: int
    invoice_number: str
    customer_id: int
    status: InvoiceStatus
    date: dt_date
    due_date: Optional[dt_date]
    terms: Optional[str]
    po_number: Optional[str]
    contact_id: Optional[int] = None
    # the contact's name as saved with the pick, which the Attn line prints
    contact_name: Optional[str] = None
    bill_address1: Optional[str]
    bill_address2: Optional[str]
    bill_city: Optional[str]
    bill_state: Optional[str]
    bill_zip: Optional[str]
    # Whom the invoice was billed to, frozen with the address when it was
    # made (#638, W-59): the parent of a sub-customer billed with it, else
    # the customer. What the printed Bill To block shows.
    bill_to_customer_id: Optional[int] = None
    bill_to_name: Optional[str] = None
    bill_to_country: Optional[str] = None
    ship_address1: Optional[str]
    ship_address2: Optional[str]
    ship_city: Optional[str]
    ship_state: Optional[str]
    ship_zip: Optional[str]
    # The Ship To's country, frozen with the ship-to street (round 3): the
    # customer's own ship country when the invoice was made or moved to
    # it, or what a request gave. What the printed Ship To block shows.
    ship_to_country: Optional[str] = None
    subtotal: AmountOut
    tax_rate: TaxRateOut
    tax_amount: AmountOut
    total: AmountOut
    amount_paid: AmountOut
    balance_due: AmountOut
    # Construction progress billing (#555): retainage held this period (to
    # Retainage Receivable, 1150), retainage billed back (released), and the
    # owner pay application this invoice came from. Zero/null otherwise.
    retainage_held: Decimal = Decimal("0")
    retainage_released: Decimal = Decimal("0")
    pay_application_id: Optional[int] = None
    # Filled by GET /invoices/{id} only: the pay application's number (#751).
    pay_application_number: Optional[str] = None
    # Filled by GET /invoices/{id} only: the invoice bills nothing but a
    # retainage release, so it reads as one (#751).
    release_only: bool = False
    # Filled by GET /invoices/{id} only: what a pay application's invoice with
    # no lines bills (the release, the retainage given back by a lower
    # percent, or held), the rows printed in place of an empty table (#815).
    retainage_lines: list[RetainageLine] = []
    # Filled by GET /invoices/{id} only: the purchase orders that fill this
    # invoice (#986), oldest first. Nothing posts on a link.
    linked_purchase_orders: list[LinkedPurchaseOrder] = []
    # Filled by GET /invoices/{id} only: the payments and credit memos
    # applied to this invoice (#1653), oldest first.
    applied_money: list[AppliedMoney] = []
    # The newest send of this invoice that went out (#780), from the email
    # log: when, and to whom. Read-only and null until one has; a failed
    # send leaves them as they were. Filled by the list, the read, an edit,
    # Mark as Sent and a void (a new or duplicated invoice has none). An
    # email does not change the status: Mark as Sent is its own action.
    last_emailed_at: Optional[datetime] = None
    last_emailed_to: Optional[str] = None
    notes: Optional[str]
    class_id: Optional[int] = None
    job_id: Optional[int] = None
    # Set by convert and duplicate only: the jobs of another customer the
    # copy left off, as "Customer: Job" (a stored job from before the rule
    # that an invoice carries its own customer's jobs). Empty otherwise.
    jobs_left_off: list[str] = []
    # Set by create and edit only (#642): a sentence for each stock item the
    # sale took past what was on hand ("Widget: 2 on hand; this sale takes
    # it to -4."). The sale posted; this says what it did. Empty otherwise.
    warnings: list[str] = []
    # On the answer to a create or an update only: the exemption certificate
    # behind an exempt sale (the tax-exempt customer's, or the exempt job's)
    # is missing, or expired as of the document's date
    # (services/tax_exemption.certificate_warning). The sale is exempt all
    # the same; this is for the person to be told. Null otherwise.
    tax_note: Optional[str] = None
    # On a void: where the balance went, as a sentence (an invoice the
    # QuickBooks Online import carried over, #704).
    notice: Optional[str] = None
    is_sales_receipt: bool = False
    tax_exempt: bool = False
    # its own copy of the job's certificate, taken when it was made exempt
    # (#864); none: the PDF says plain "Sales tax exempt"
    exempt_certificate_number: Optional[str] = None
    exempt_certificate_state: Optional[str] = None
    exempt_certificate_kind: Optional[str] = None
    exempt_certificate_expires: Optional[dt_date] = None
    is_pledge: bool = False
    fair_value_amount: Optional[Decimal] = None
    fair_value_description: Optional[str] = None
    recurring_invoice_id: Optional[int] = None
    currency: Optional[str] = None
    exchange_rate: Optional[Decimal] = None
    no_online_payment: bool = Field(False, description=NO_ONLINE_PAYMENT_DESCRIPTION)
    payment_token: Optional[str] = None
    checkout_provider: Optional[str] = None
    # Stripe's own number for an invoice sent through Stripe Invoicing (#1692)
    stripe_invoice_number: Optional[str] = None
    lines: list[InvoiceLineResponse] = []
    # From the terms (#664): the early-payment discount the terms offer and
    # the last day to take it, as the document prints it; and a sentence
    # when the terms aren't on the list and aren't Net N, so the due date
    # was the old 30 days.
    discount_percent: Optional[Decimal] = None
    discount_date: Optional[dt_date] = None
    discount_line: Optional[str] = None
    # Set once the discount has been taken (#664): the memo and amount,
    # shown in place of the offer, which is then cleared.
    discount_taken: Optional[DiscountTaken] = None
    terms_note: Optional[str] = None
    # The terms-list entry the invoice is tied to (#664), the one its due
    # date and discount are read from; null when it is tied to none (free
    # text, an import, or one saved before the list), #810.
    payment_term_id: Optional[int] = Field(
        None,
        description=(
            "The payment term (GET /api/payment-terms/{id}) the invoice is "
            "tied to, which its due date and discount follow; null when it "
            "is tied to none."
        ),
    )
    customer_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    # What an edit sends back in If-Match so a save against a record someone
    # else changed is refused (#1949).
    version: Optional[str] = None

    model_config = {"from_attributes": True}

    @field_serializer("payment_token")
    def _payment_token(self, value):
        # The token is the whole of the invoice's payment link, which a
        # read-only or an accountant reader is refused (#822): they are not
        # handed it here either.
        from app.services.request_context import pay_link_hidden

        return None if pay_link_hidden.get() else value

    @field_serializer("last_emailed_at")
    def _last_emailed_at(self, value):
        # The log's stamps are naive UTC. Written with "+00:00", the way
        # /api/email-log writes the same send's sent_at (#811), so a browser
        # does not read it as local time.
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
