# ============================================================================
# Bills & Bill Payments — full AP mirror of the AR system
# Feature 1: Enter bills, track payables, pay bills
# Journal: Bill create → DR Expense, CR AP (2000)
#          Bill payment → DR AP (2000), CR Bank
# ============================================================================

import enum

from sqlalchemy import (
    Boolean,
    Column,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    Enum,
    ForeignKey,
    Index,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.versioned import Versioned
from app.models.payments import SettlesLine
from app.models.column_types import DocumentTaxRate


class BillStatus(str, enum.Enum):
    DRAFT = "draft"
    UNPAID = "unpaid"
    PARTIAL = "partial"
    PAID = "paid"
    VOID = "void"


class Bill(Versioned, Base):
    __tablename__ = "bills"
    # One bill per vendor invoice number (#501): the route's check is a
    # read, which two sign-ins on PostgreSQL can both pass; the index is
    # what refuses the second.
    __table_args__ = (
        Index("uq_bills_vendor_bill_number", "vendor_id", "bill_number", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    bill_number = Column(String(100), nullable=False)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=False, index=True)
    status = Column(Enum(BillStatus), default=BillStatus.UNPAID, index=True)
    po_id = Column(
        Integer,
        ForeignKey("purchase_orders.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=True)
    terms = Column(String(50), default="Net 30")
    # The list entry these terms named when the bill was saved (#664),
    # whose rule gives its discount; NULL for text that named none then
    # (free text, or a bill from before the list), which keeps the old
    # reading of "Net N" and nothing more, however the list changes later.
    payment_term_id = Column(Integer, ForeignKey("payment_terms.id"), nullable=True)
    ref_number = Column(String(100), nullable=True)

    subtotal = Column(Numeric(15, 2), default=0)
    tax_rate = Column(
        DocumentTaxRate, nullable=False, default=0, server_default="0"
    )  # a fraction: 8.875% is 0.08875
    tax_amount = Column(Numeric(15, 2), default=0)
    total = Column(Numeric(15, 2), default=0)
    amount_paid = Column(Numeric(15, 2), default=0)
    balance_due = Column(Numeric(15, 2), default=0)

    # Construction (#553): retainage held back on this bill (credited to
    # Retainage Payable, 2050, instead of A/P), and the sub's lien-waiver
    # status for the period. Retainage release is #555.
    retainage_held = Column(Numeric(15, 2), nullable=False, default=0)
    # Retainage released on this bill (#555): a release bill debits Retainage
    # Payable (2050) and credits A/P for this amount, payable through Pay Bills.
    retainage_released = Column(Numeric(15, 2), nullable=False, default=0)
    # True once a request named retainage_held (a figure set by hand); a
    # converted bill whose figure is still the commitment's rate on its
    # subtotal stays False and follows the rate on every re-post.
    retainage_manual = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    lien_waiver_status = Column(String(16), nullable=True)

    notes = Column(Text, nullable=True)
    # Payment hold: blocks the bill from being selected or posted in Pay Bills
    # until explicitly released.
    on_hold = Column(Boolean, nullable=False, default=False, server_default=false())
    hold_reason = Column(String(500), nullable=True)
    # Who placed the hold (#1569): "program" when SlowBooks Pro placed it
    # from the paperwork facts (app/services/program_holds.py), NULL for a
    # person's hold or none. hold_facts names the facts it was placed for
    # ("coi_expired:2026-11-30,no_w9"), so a release can say which ones a
    # person let go.
    hold_placed_by = Column(String(16), nullable=True)
    hold_facts = Column(String(500), nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=True, index=True
    )

    # Class tracking dimension (QB-style); NULL groups with Uncategorized
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    # Job-costing dimension (QB "Customer:Job"); NULL = no job
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)

    # Multi-currency: document currency + rate it was booked at (GL is home)
    currency = Column(String(3), nullable=True)
    exchange_rate = Column(Numeric(18, 8), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    vendor = relationship("Vendor", backref="bills")
    purchase_order = relationship("PurchaseOrder", foreign_keys=[po_id])
    lines = relationship(
        "BillLine",
        back_populates="bill",
        cascade="all, delete-orphan",
        order_by="BillLine.line_order",
    )
    transaction = relationship("Transaction", foreign_keys=[transaction_id])


class BillLine(Base):
    __tablename__ = "bill_lines"

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(
        Integer, ForeignKey("bills.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_id = Column(Integer, ForeignKey("items.id"), nullable=True, index=True)
    account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=True, index=True
    )  # expense account
    description = Column(Text, nullable=True)
    quantity = Column(Numeric(12, 4), default=1)
    rate = Column(Numeric(17, 4), default=0)  # unit price, to 4 places
    amount = Column(Numeric(15, 2), default=0)
    # Per-line job / class; NULL falls back to the transaction header
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    cost_code_id = Column(
        Integer, ForeignKey("cost_codes.id"), nullable=True, index=True
    )
    # Per-line cost type; NULL falls back to the cost code's default.
    cost_type = Column(String(20), nullable=True)
    # Construction (#553): the commitment line this bill line draws on, so
    # partial billing can tally billed-to-date per schedule-of-values line.
    purchase_order_line_id = Column(
        Integer,
        ForeignKey("purchase_order_lines.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    function = Column(String(20), nullable=True)  # nonprofit function
    # Construction (#1568): the piece of equipment this cost is for (a
    # repair, fuel, a rental); it rides to the line's journal line, which is
    # what the equipment report reads. NULL = no unit.
    equipment_id = Column(
        Integer, ForeignKey("equipment.id"), nullable=True, index=True
    )
    # Cost billable to the job's customer; set when it is pulled onto an invoice
    is_billable = Column(Boolean, nullable=False, default=False)
    billed_invoice_line_id = Column(
        Integer, ForeignKey("invoice_lines.id"), nullable=True, index=True
    )
    line_order = Column(Integer, default=0)
    # Use tax on the line (construction): None follows the job's sales tax
    # rule (a material line on a "contractor pays" job, on a bill that
    # carries no sales tax), True accrues it anyway, False never.
    use_tax = Column(Boolean, nullable=True)
    # The use-tax rate (a fraction) the line accrued at, set when its use tax
    # first accrues; an edit re-posts at it, not at today's setting. None for
    # a line that accrued none.
    use_tax_rate = Column(Numeric(7, 6), nullable=True)

    bill = relationship("Bill", back_populates="lines")
    item = relationship("Item")
    account = relationship("Account")


class BillPayment(Base):
    __tablename__ = "bill_payments"

    id = Column(Integer, primary_key=True, index=True)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=False, index=True)
    date = Column(Date, nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    method = Column(String(50), nullable=True)
    check_number = Column(String(50), nullable=True)
    pay_from_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=True, index=True
    )
    notes = Column(Text, nullable=True)
    # Multi-currency: payment currency + rate it settled at (GL is home)
    currency = Column(String(3), nullable=True)
    exchange_rate = Column(Numeric(18, 8), nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=True, index=True
    )
    is_voided = Column(Boolean, default=False, nullable=False)
    # Construction (#553): paid to a Sub whose certificate of insurance had
    # expired, by explicit override; the note says which certificate.
    coi_override = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    coi_override_note = Column(String(200), nullable=True)
    # An early-payment discount taken against the terms (#664): the payment
    # said allow_discount_override, and the note says who and on what.
    discount_override = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    discount_override_note = Column(Text, nullable=True)
    # The class the payment's own posted lines carry (#686): the bank, A/P
    # and any early-payment discount taken with it. None posts as before.
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    # Void-and-replace (#689): a posted bill payment with no edit of its own is
    # changed by voiding it and posting a new one; each names the other.
    # Plain ids, no foreign key: both rows always stay (a void keeps the
    # original). NULL on everything else.
    replaces_id = Column(Integer, nullable=True)
    replaced_by_id = Column(Integer, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    vendor = relationship("Vendor", backref="bill_payments")
    pay_from_account = relationship("Account", foreign_keys=[pay_from_account_id])
    transaction = relationship("Transaction", foreign_keys=[transaction_id])
    allocations = relationship(
        "BillPaymentAllocation",
        back_populates="bill_payment",
        cascade="all, delete-orphan",
    )
    ledger_applications = relationship(
        "BillPaymentLedgerApplication",
        back_populates="bill_payment",
        cascade="all, delete-orphan",
        order_by="BillPaymentLedgerApplication.id",
    )


class BillPaymentAllocation(Base):
    __tablename__ = "bill_payment_allocations"

    id = Column(Integer, primary_key=True, index=True)
    bill_payment_id = Column(
        Integer,
        ForeignKey("bill_payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bill_id = Column(
        Integer,
        ForeignKey("bills.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount = Column(Numeric(15, 2), nullable=False)

    bill_payment = relationship("BillPayment", back_populates="allocations")
    bill = relationship("Bill", backref="payment_allocations")


class BillPaymentLedgerApplication(SettlesLine, Base):
    """The part of a bill payment that settles a journal line (#1288): a line
    on Accounts Payable, not a bill's or another document's posting, in an
    entry that names the payment's vendor. Read as an allocation is: it counts
    while the payment stands. In home currency."""

    __tablename__ = "bill_payment_ledger_applications"

    id = Column(Integer, primary_key=True, index=True)
    bill_payment_id = Column(
        Integer,
        ForeignKey("bill_payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_line_id = Column(
        Integer,
        ForeignKey("transaction_lines.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount = Column(Numeric(15, 2), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    bill_payment = relationship("BillPayment", back_populates="ledger_applications")
    line = relationship("TransactionLine")


class BillHoldRelease(Base):
    """A paperwork fact a person let go on a bill (#1569): releasing a hold
    records the facts that stood behind it then, and SlowBooks Pro does not
    hold the bill again, or suggest it, for one of them. A new fact (another
    paid bill without its waiver, a certificate that expired on a later
    date) is a new key and is not covered."""

    __tablename__ = "bill_hold_releases"
    __table_args__ = (
        Index("uq_bill_hold_releases_bill_fact", "bill_id", "fact_key", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True)
    bill_id = Column(
        Integer, ForeignKey("bills.id", ondelete="CASCADE"), nullable=False
    )
    fact_key = Column(String(100), nullable=False)
    released_by = Column(String(150), nullable=True)
    released_at = Column(DateTime(timezone=True), server_default=func.now())
