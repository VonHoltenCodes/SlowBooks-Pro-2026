# ============================================================================
# Billing schedule (#1090) — a customer's purchase order billed in milestones.
#
# A job can carry one billing schedule: the customer's PO number and value,
# and the milestones that value is billed in ("25% upon order", "50% upon
# delivery"). A milestone names the event or the date it waits on; the event
# is marked complete by hand, and the milestone is then invoiced on its own.
# The schedule keeps what has been invoiced, what has been paid and what is
# left to bill.
#
# Nothing here posts: a milestone's invoice is an ordinary invoice, made by
# the one path every invoice is made by. A milestone's status is read from
# what it points at, never stored, so voiding its invoice puts it back to
# ready to invoice with nothing to keep in step.
#
# A job uses one billing tool: a job on a billing schedule has no schedule of
# values and no pay applications, and the other way round. See
# app/services/billing_schedules.py.
# ============================================================================

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base

MILESTONE_STATUSES = ("pending", "ready", "invoiced", "paid")


class BillingSchedule(Base):
    __tablename__ = "billing_schedules"

    id = Column(Integer, primary_key=True, index=True)
    # One schedule per job
    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    # The customer's own purchase order: its number, its date and its value
    po_number = Column(String(100), nullable=True)
    po_date = Column(Date, nullable=True)
    total_amount = Column(Numeric(15, 2), nullable=False, default=0)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job = relationship("Job")
    milestones = relationship(
        "BillingMilestone",
        back_populates="schedule",
        cascade="all, delete-orphan",
        order_by="BillingMilestone.line_no",
    )


class BillingMilestone(Base):
    """One row of a billing schedule: what is billed, how much, and what it
    waits on."""

    __tablename__ = "billing_milestones"

    id = Column(Integer, primary_key=True, index=True)
    billing_schedule_id = Column(
        Integer,
        ForeignKey("billing_schedules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_no = Column(Integer, nullable=False, default=1)  # 1-based order
    description = Column(String(200), nullable=False)
    # A share of the PO value, when the milestone was entered as one; the
    # amount is then that share, and follows the PO value until it is invoiced
    percent = Column(Numeric(7, 4), nullable=True)
    amount = Column(Numeric(15, 2), nullable=False, default=0)
    # What it waits on: an event ("Drawing approval"), a date, or both (the
    # date the event is expected). An event is marked complete by hand.
    event = Column(String(200), nullable=True)
    due_date = Column(Date, nullable=True)
    completed_on = Column(Date, nullable=True)
    # Whether its invoice line is taxable: off unless ticked. The amount is
    # before tax; a taxable milestone's invoice adds sales tax on top.
    is_taxable = Column(Boolean, nullable=False, default=False, server_default=false())
    # The invoice that billed it. Voiding that invoice clears this.
    invoice_id = Column(
        Integer, ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    schedule = relationship("BillingSchedule", back_populates="milestones")
    invoice = relationship("Invoice")
