# ============================================================================
# Lien waivers (#555) — the waiver the contractor gives its owner with each
# payment. One record per payment, job and type: conditional or unconditional,
# progress or final. No accounting; the record prints a waiver (PDF) with the
# part of the payment applied to the job and the through date.
# ============================================================================

from sqlalchemy import (
    Index,
    Column,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    ForeignKey,
    UniqueConstraint,
    Boolean,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base

# conditional = effective once the payment is received; unconditional = the
# payment has been received. progress = work through a date; final = the job.
LIEN_WAIVER_TYPES = (
    "conditional_progress",
    "unconditional_progress",
    "conditional_final",
    "unconditional_final",
)


class LienWaiver(Base):
    __tablename__ = "lien_waivers"
    __table_args__ = (
        UniqueConstraint(
            "payment_id",
            "job_id",
            "waiver_type",
            name="uq_lien_waiver_payment_job_type",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True)
    pay_application_id = Column(
        Integer, ForeignKey("pay_applications.id", ondelete="SET NULL"), nullable=True
    )
    waiver_type = Column(String(24), nullable=False)
    # The part of the payment applied to the job's invoices when the waiver
    # was made (the whole payment when it carries no job).
    amount = Column(Numeric(15, 2), nullable=False)
    # Work is waived through this date (a final waiver covers the whole job).
    through_date = Column(Date, nullable=True)
    signed_by = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    payment = relationship("Payment")
    job = relationship("Job")
    pay_application = relationship("PayApplication")


# ============================================================================
# Lien waivers received (#1569) — the other direction: the waiver a sub or a
# supplier gives the contractor for what the contractor paid them. One record
# per waiver in hand: who gave it, the job, the bill (and the commitment it
# was billed against), the kind, the through date, the amount, the day it
# came in, and the signed paper attached through the app's attachments
# (entity type "incoming_lien_waiver"). No accounting; an unconditional one
# is what a paid bill's "no unconditional waiver on file" hold looks for
# (app/services/program_holds.py).
# ============================================================================


class IncomingLienWaiver(Base):
    __tablename__ = "incoming_lien_waivers"
    __table_args__ = (
        Index("ix_incoming_lien_waivers_vendor_job", "vendor_id", "job_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    vendor_id = Column(
        Integer, ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False
    )
    job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    bill_id = Column(
        Integer,
        ForeignKey("bills.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    purchase_order_id = Column(
        Integer, ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    waiver_type = Column(String(24), nullable=False)
    # The amount the waiver names, as typed from the paper.
    amount = Column(Numeric(15, 2), nullable=False)
    # Work waived through this date (a final waiver may leave it blank).
    through_date = Column(Date, nullable=True)
    received_date = Column(Date, nullable=False)
    signed_by = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    vendor = relationship("Vendor")
    job = relationship("Job")
    bill = relationship("Bill")
    purchase_order = relationship("PurchaseOrder")


# The notices a contractor receives (#1569): a sub's or supplier's
# preliminary notice, a notice of intent to lien, a lien claim. Every date
# here is the one the user typed from the paper; SlowBooks Pro works out no
# deadline from them, by any state's law.
LIEN_NOTICE_KINDS = (
    "preliminary",
    "intent_to_lien",
    "lien_claim",
    "other",
)


class LienNotice(Base):
    __tablename__ = "lien_notices"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(
        Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Who sent it: one of the vendors, or a name typed (a sub-sub, a
    # supplier the contractor does not buy from).
    vendor_id = Column(
        Integer, ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True
    )
    sender_name = Column(String(200), nullable=True)
    notice_kind = Column(String(24), nullable=False)
    # The date printed on the notice, and the day it came in.
    notice_date = Column(Date, nullable=True)
    received_date = Column(Date, nullable=False)
    # The amount the notice names, if it names one.
    amount = Column(Numeric(15, 2), nullable=True)
    notes = Column(Text, nullable=True)
    # A notice from a second-tier party (2.33.1): the Sub the sender works
    # for, and whether the sender asked to be paid by joint check. While
    # joint_check is on, an open bill of that Sub on this job gets the
    # "joint check" paperwork fact (app/services/program_holds.py); a
    # person turns it off once the arrangement is made, or releases the
    # hold. Nothing here works out a date.
    subcontractor_id = Column(
        Integer, ForeignKey("vendors.id", ondelete="SET NULL"), nullable=True
    )
    joint_check = Column(Boolean, nullable=False, default=False, server_default=false())
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    job = relationship("Job")
    vendor = relationship("Vendor", foreign_keys=[vendor_id])
    subcontractor = relationship("Vendor", foreign_keys=[subcontractor_id])
