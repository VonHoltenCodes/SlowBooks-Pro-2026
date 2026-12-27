# ============================================================================
# Time tracking — daily time entries that feed pay runs
# Tier 1.4: regular / overtime / doubletime capture with an approval workflow.
# ============================================================================

import enum

from sqlalchemy import (
    Boolean,
    Column,
    Index,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    Enum,
    ForeignKey,
    false,
    func,
    or_,
)
from sqlalchemy.orm import relationship

from app.database import Base


class TimeEntryStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"


class TimeEntry(Base):
    __tablename__ = "time_entries"
    __table_args__ = (
        Index("ix_time_entries_employee_date_id", "employee_id", "date", "id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(
        Integer, ForeignKey("employees.id"), nullable=False, index=True
    )
    date = Column(Date, nullable=False, index=True)

    hours_regular = Column(Numeric(10, 2), default=0)
    hours_overtime = Column(Numeric(10, 2), default=0)
    hours_doubletime = Column(Numeric(10, 2), default=0)

    # Optional job-costing link. Items double as the project list in this app.
    project_id = Column(Integer, ForeignKey("items.id"), nullable=True)
    # The live job-costing link (project_id above is a dead legacy column).
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    cost_code_id = Column(Integer, ForeignKey("cost_codes.id"), nullable=True)
    # Set once the entry has been posted to its job as labor cost
    job_cost_id = Column(Integer, ForeignKey("job_costs.id"), nullable=True)
    # Native customer/work type are separate from imported QuickBooks labels.
    customer_id = Column(
        Integer,
        ForeignKey("customers.id", name="fk_time_entries_customer_id"),
        nullable=True,
        index=True,
    )
    work_type_id = Column(
        Integer,
        ForeignKey("items.id", name="fk_time_entries_work_type_id"),
        nullable=True,
        index=True,
    )
    billable = Column(Boolean, nullable=False, default=False, server_default=false())
    portal_entered = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    return_reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    # Union payroll (#1654): the classification the hours were worked in,
    # of the employee's home local or of another local whose area the work
    # was in (NULL = the employee's own classification), and whether they
    # are paid at the wage row's second wage (shift or off-hours work).
    union_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True, index=True
    )
    union_second_wage = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # The sheet's options (#1654): the regular / overtime / double-time
    # split was changed by hand, so an overtime rule's recompute keeps it;
    # the hours carry deductions but no employer fund (an apprentice school
    # day); and the sheet extras chosen for the entry, a JSON list of
    # union_sheet_extras ids (premiums for its hours, allowances for its day).
    union_split_by_hand = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    union_no_contribution = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    union_extras_json = Column(Text, nullable=True)

    # Time that came from QuickBooks Desktop's Time by Name by Job detail
    # report (#323): the importer's name (a pay run never sweeps imported
    # history; a second upload posts nothing twice, by source_ref), the
    # report's billing status (not_billable, unbilled, billed), its service
    # item and the customer or job label as QuickBooks printed it, kept
    # even when it is no job on the Jobs list. NULL on time entered here.
    source = Column(String(40), nullable=True)
    source_ref = Column(String(64), nullable=True, index=True)
    billing = Column(String(20), nullable=True)
    service = Column(String(200), nullable=True)
    customer_job = Column(String(300), nullable=True)

    status = Column(Enum(TimeEntryStatus), default=TimeEntryStatus.DRAFT)
    approved_by = Column(String(200), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)

    # Set once the entry has been rolled into a processed pay run, so it is
    # never double-paid.
    pay_run_id = Column(Integer, ForeignKey("pay_runs.id"), nullable=True, index=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    customer = relationship("Customer")
    work_type = relationship("Item", foreign_keys=[work_type_id])
    employee = relationship("Employee")
    job = relationship("Job")
    cost_code = relationship("CostCode")
    union_classification = relationship("UnionClassification")


def moves_costs():
    """The entries whose hours may weigh a cost allocation, as a filter: time
    the office entered whatever its status, as always, and time an employee
    entered in the portal once an administrator approved the week (#1805)."""
    return or_(
        TimeEntry.portal_entered.is_(False),
        TimeEntry.status == TimeEntryStatus.APPROVED,
    )
