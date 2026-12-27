# ============================================================================
# Payments and their allocations across invoices.
# ============================================================================

from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    Boolean,
    ForeignKey,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base


class SettlesLine:
    """What a payment's application to a journal line says of the entry the
    line is in, for the screens."""

    @property
    def transaction_id(self):
        return self.line.transaction_id

    @property
    def date(self):
        return self.line.transaction.date

    @property
    def reference(self):
        return self.line.transaction.reference or None

    @property
    def description(self):
        return self.line.description or self.line.transaction.description or None


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(
        Integer, ForeignKey("customers.id"), nullable=False, index=True
    )
    date = Column(Date, nullable=False, index=True)
    amount = Column(Numeric(15, 2), nullable=False)
    method = Column(String(50), nullable=True)  # check, cash, credit_card, etc.
    check_number = Column(String(50), nullable=True)
    reference = Column(String(100), nullable=True)
    deposit_to_account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=True, index=True
    )
    notes = Column(Text, nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=True, index=True
    )
    is_voided = Column(Boolean, default=False)
    # An early-payment discount taken against the terms (#664): the payment
    # said allow_discount_override, and the note says who and on what.
    discount_override = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    discount_override_note = Column(Text, nullable=True)
    # The class the payment's own posted lines carry (#686): the bank, A/R
    # and any early-payment discount taken with it. None posts as before.
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)
    # Void-and-replace (#689): a posted payment with no edit of its own is
    # changed by voiding it and posting a new one; each names the other.
    # Plain ids, no foreign key: both rows always stay (a void keeps the
    # original). NULL on everything else.
    replaces_id = Column(Integer, nullable=True)
    replaced_by_id = Column(Integer, nullable=True)

    # Multi-currency: document currency + rate it was booked at (GL is home)
    currency = Column(String(3), nullable=True)
    exchange_rate = Column(Numeric(18, 8), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    customer = relationship("Customer", backref="payments")
    deposit_to_account = relationship("Account", foreign_keys=[deposit_to_account_id])
    transaction = relationship("Transaction", foreign_keys=[transaction_id])
    allocations = relationship(
        "PaymentAllocation", back_populates="payment", cascade="all, delete-orphan"
    )
    ledger_applications = relationship(
        "PaymentLedgerApplication",
        back_populates="payment",
        cascade="all, delete-orphan",
        order_by="PaymentLedgerApplication.id",
    )


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount = Column(Numeric(15, 2), nullable=False)
    # Applied later from the payment's remainder (POST /payments/{id}/apply),
    # not when the payment was received: no early-payment discount goes with
    # it (#665).
    from_remainder = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )

    payment = relationship("Payment", back_populates="allocations")
    invoice = relationship("Invoice", backref="payment_allocations")


class PaymentLedgerApplication(SettlesLine, Base):
    """The part of a payment that settles a journal line (#1288): a line on
    Accounts Receivable, not an invoice's or another document's posting, that
    names the payment's customer. Kept beside the allocations and read as
    they are: it counts while the payment stands, so a void or a return
    leaves the row and opens the line again. In home currency."""

    __tablename__ = "payment_ledger_applications"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id", ondelete="CASCADE"),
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

    payment = relationship("Payment", back_populates="ledger_applications")
    line = relationship("TransactionLine")
