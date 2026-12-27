from datetime import date as dt_date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, StrictBool, model_validator
from app.schemas.common import Discount, StrictId, StrictModel, WholeCents
from app.schemas.customer_refunds import CreditRefundOut, PaymentReturnOut

# Whole cents only (#747): a finer amount is refused, never rounded.
PaymentAmount = WholeCents("A payment amount")
AllocationAmount = WholeCents("An allocation amount")


class PaymentAllocationCreate(StrictModel):
    invoice_id: int
    amount: AllocationAmount
    # An early-payment discount the customer took on this invoice (#664),
    # on top of `amount`: posted to the payment's discount_account_id.
    # Taken when the payment is received, not when a remainder is applied.
    discount: Discount = Decimal("0")


class PaymentAllocationResponse(BaseModel):
    id: int
    invoice_id: int
    amount: Decimal
    # The invoice's own number, for a person to read ("1001", not the id)
    invoice_number: Optional[str] = None
    # Whether the payment view may offer "Take discount" on this allocation
    # (#665): only when the invoice's terms offer one, none was taken, the
    # money was not applied later from a remainder, and neither the payment
    # nor the invoice is void or foreign-currency. The JS hides the button
    # on false, so it is never offered where the click would be refused.
    can_take_discount: bool = False

    model_config = {"from_attributes": True}


class LedgerApplicationCreate(StrictModel):
    """A part of a payment applied to a journal line (#1288): the id of a
    line on Accounts Receivable naming the payment's customer, or for a bill
    payment one on Accounts Payable in an entry naming its vendor. GET
    /api/journal/{id} lists an entry's lines with their ids."""

    transaction_line_id: StrictId
    amount: AllocationAmount


class LedgerApplicationResponse(BaseModel):
    id: int
    transaction_line_id: int
    # the journal entry the line is in, as a person finds it
    transaction_id: int
    date: dt_date
    reference: Optional[str] = None
    description: Optional[str] = None
    amount: Decimal

    model_config = {"from_attributes": True}


class PaymentCreate(StrictModel):
    customer_id: int
    date: dt_date
    amount: PaymentAmount
    method: Optional[str] = None
    check_number: Optional[str] = None
    reference: Optional[str] = None
    deposit_to_account_id: Optional[int] = None
    notes: Optional[str] = None
    currency: Optional[str] = None
    exchange_rate: Optional[Decimal] = None
    allocations: list[PaymentAllocationCreate] = []
    # The journal lines it is applied to (#1288), beside the invoices. When a
    # payment is replaced, leaving this out keeps the ones it has; an empty
    # list drops them.
    ledger_applications: Optional[list[LedgerApplicationCreate]] = None
    # Where the allocations' discounts post (#664): required when one takes
    # a discount, refused when none does.
    discount_account_id: Optional[StrictId] = None
    # Take a discount the invoice's terms don't offer: none at all, after
    # its date, more than its percent, or a second one (#664). Each refusal
    # names this field.
    allow_discount_override: StrictBool = False
    # The class the payment's own lines carry (#686): the bank, A/R and the
    # discounts taken with it. Unknown is 404, archived 400, as a transfer.
    class_id: Optional[int] = None
    # Deposit To a customer deposit or retainer account (#1237): apply more
    # than the account holds. Without it that is refused; ignored for any
    # other account.
    allow_overdraw: StrictBool = False


class PaymentApply(StrictModel):
    """Apply the unapplied part of an earlier payment to open invoices of
    the same customer, to journal lines naming that customer (#1288), or
    both."""

    allocations: list[PaymentAllocationCreate] = []
    ledger_applications: list[LedgerApplicationCreate] = []

    @model_validator(mode="after")
    def _something(self):
        if not self.allocations and not self.ledger_applications:
            raise ValueError(
                "Name at least one invoice (allocations) or journal line "
                "(ledger_applications) to apply the payment to"
            )
        return self


class PaymentDiscountResponse(BaseModel):
    """A discount the customer took with this payment: the credit memo
    applied to the invoice (#664)."""

    invoice_id: int
    invoice_number: Optional[str] = None
    amount: Decimal
    credit_memo_id: int
    memo_number: str
    account_id: Optional[int] = None
    # taken against the terms, with allow_discount_override (#665)
    override: bool = False


class PaymentResponse(BaseModel):
    id: int
    customer_id: int
    date: dt_date
    amount: Decimal
    method: Optional[str]
    check_number: Optional[str]
    reference: Optional[str]
    deposit_to_account_id: Optional[int]
    notes: Optional[str]
    allocations: list[PaymentAllocationResponse] = []
    # The journal lines it is applied to (#1288); empty when none.
    ledger_applications: list[LedgerApplicationResponse] = []
    customer_name: Optional[str] = None
    is_voided: bool = False
    created_at: datetime
    currency: Optional[str] = None
    # The part of the payment not applied to any invoice or journal line: a credit the
    # customer holds, which can be applied later (0 once voided), less what
    # was refunded (#1840).
    unapplied: Decimal = Decimal("0")
    # What was paid back to the customer from it, and each refund that stands.
    refunded: Decimal = Decimal("0")
    refunds: list[CreditRefundOut] = []
    # The bank sent it back (#1841): it pays nothing while this stands.
    returned: Optional[PaymentReturnOut] = None
    # On the single-payment read: the deposit it is in, as a sentence.
    deposited_in: Optional[str] = None
    # On a void: a caution the screen shows, e.g. the payment was already
    # paid out by its provider (#584). The void still went through.
    warning: Optional[str] = None
    # On a void: where the balance went, as a sentence (a payment the
    # QuickBooks Online import carried over, #704).
    notice: Optional[str] = None
    # On the single-payment read: an online payment whose processing fee is
    # booked, so the Void confirm can ask whether the provider refunded it.
    has_provider_fee: bool = False
    # On the single-payment read: the fee a card processor kept out of it
    # (#1689), the account it went to, and what reached the bank. `amount`
    # is the whole payment, fee included.
    processing_fee: Optional[Decimal] = None
    processing_fee_account_id: Optional[int] = None
    processing_fee_account_name: Optional[str] = None
    net_received: Optional[Decimal] = None
    # The early-payment discounts taken with it (#664); empty when none.
    discounts: list[PaymentDiscountResponse] = []
    # A discount taken against the terms (#665): who, on what, and why.
    discount_override: bool = False
    discount_override_note: Optional[str] = None
    # its class (#686), and the class's name for the view
    class_id: Optional[int] = None
    class_name: Optional[str] = None
    # Void-and-replace (#689): the payment this one replaced, and the one that
    # replaced it (this one is then void).
    replaces_id: Optional[int] = None
    replaced_by_id: Optional[int] = None

    model_config = {"from_attributes": True}


class PaymentDiscountAdd(StrictModel):
    """An early-payment discount taken after the payment that paid the rest
    (#665): the customer paid 98 of 100 within the window, and the 2 is
    recorded against that payment, dated as it is."""

    invoice_id: StrictId
    discount: Discount
    discount_account_id: StrictId
    allow_discount_override: StrictBool = False
