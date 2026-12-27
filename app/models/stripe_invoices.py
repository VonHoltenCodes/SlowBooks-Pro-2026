"""What Stripe holds of an invoice it sent (#1692).

One row per invoice sent through Stripe Invoicing, and one per refund or
credit note recorded from it. No key is ever in either: the restricted key is
a setting, stored as every other connection secret is.
"""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    false,
)

from app.database import Base

# not at Stripe, or no longer: the last send was refused or called off
NOT_SENT = "not_sent"
# a request is working through the steps now
SENDING = "sending"
# an answer was lost: what Stripe did is not known until it is asked
UNKNOWN = "unknown"
# final at Stripe, and its figures are not the books': nothing was posted
MISMATCH = "mismatch"
# final at Stripe and in the books; Stripe has not been told to email it
RECORDED = "recorded"
# and emailed by Stripe
SENT = "sent"
# void at Stripe
VOID = "void"

# states whose figures the books hold
IN_THE_BOOKS = (RECORDED, SENT)


class StripeInvoice(Base):
    __tablename__ = "stripe_invoices"

    id = Column(Integer, primary_key=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False, unique=True)
    # Made once with the row. Every request that changes something at Stripe
    # carries an idempotency key of this, the attempt and the step; Stripe's
    # invoice carries it as metadata, so one whose id was lost is found again.
    send_key = Column(String(40), nullable=False, unique=True)
    attempt = Column(Integer, nullable=False, default=1, server_default="1")
    state = Column(String(20), nullable=False)
    livemode = Column(Boolean, nullable=False)
    started_at = Column(DateTime, nullable=False)
    # When the request working on this row last began a step. One whose
    # process ended in the middle is taken for lost a while after.
    claimed_at = Column(DateTime, nullable=False)

    stripe_customer_id = Column(String(100), nullable=True)
    stripe_invoice_id = Column(String(100), nullable=True, unique=True)
    stripe_number = Column(String(50), nullable=True)
    # draft, open, paid, uncollectible or void, as Stripe last said
    stripe_status = Column(String(20), nullable=True)
    hosted_url = Column(Text, nullable=True)

    # the lines' total here, and Stripe's three figures of the final invoice
    books_pretax = Column(Numeric(15, 2), nullable=True)
    stripe_pretax = Column(Numeric(15, 2), nullable=True)
    stripe_tax = Column(Numeric(15, 2), nullable=True)
    stripe_taxable = Column(Numeric(15, 2), nullable=True)
    stripe_total = Column(Numeric(15, 2), nullable=True)
    # JSON: the tax by jurisdiction, as Stripe broke it down
    tax_parts = Column(Text, nullable=True)

    # why the last send stopped, as a sentence
    problem = Column(Text, nullable=True)
    # JSON: what the last check found that a person has to act on
    notices = Column(Text, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    checked_at = Column(DateTime, nullable=True)
    # marked paid at Stripe with money that did not come through Stripe
    paid_outside = Column(Numeric(15, 2), nullable=True)
    # the write-off made when Stripe marked the invoice uncollectible
    write_off_memo_id = Column(Integer, nullable=True)
    # the invoice's No online payment before it went to Stripe
    was_kept_off_online = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )


class StripeInvoiceCredit(Base):
    __tablename__ = "stripe_invoice_credits"

    id = Column(Integer, primary_key=True)
    stripe_invoice_row_id = Column(
        Integer, ForeignKey("stripe_invoices.id"), nullable=False, index=True
    )
    kind = Column(String(20), nullable=False)  # refund | credit_note
    external_id = Column(String(100), nullable=False, unique=True)
    amount = Column(Numeric(15, 2), nullable=False)
    # what the tax given back was on; None for the refund of a credit note,
    # which is on the note's own row
    taxable = Column(Numeric(15, 2), nullable=True)
    credit_memo_id = Column(Integer, nullable=True)
    transaction_id = Column(Integer, nullable=True)
