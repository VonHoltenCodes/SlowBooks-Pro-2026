# ============================================================================
# Union payroll, piece 5 (#1654): certified payroll and prevailing-wage jobs.
#
#   CertifiedPayrollJob      a job marked "certified payroll required", with
#                            what the weekly report carries: the project's
#                            name, location and number, the awarding agency
#                            or prime contractor, whether the company is the
#                            prime or a subcontractor, the first payroll's
#                            week-ending date (the report weeks and their
#                            numbers count from it), the signer last typed,
#                            and the wage determination that governs the job
#                            (a union local of the kind "prevailing_wage").
#   CertifiedPayrollReport   one week's report of a job as saved: its number,
#                            the Statement of Compliance (signer, fringe
#                            choice, exceptions, remarks) and a digest of the
#                            figures when it was last printed or exported, so
#                            the page can say the week has changed since. The
#                            figures themselves are always read again from
#                            the frozen pay stub lines.
#   CertifiedPayrollClass    what an employee's classification is on a job
#                            when no entry names one (typed on the report),
#                            and, for a union employee on a determination
#                            job, the determination's classification their
#                            pay is compared with. One per employee and job.
#   PrevailingPlanCredit     what the company already pays per hour toward
#                            bona fide plans for an employee who is not in a
#                            union: it reduces the cash owed in lieu of a
#                            determination's fringes. Typed, with a note.
#   PayStubCertifiedEntry    a time entry as one pay stub paid it, frozen
#                            when the run is figured (Union Payroll on): the
#                            job, the day, the hours, the classification and
#                            the straight-time rate paid, and for a
#                            prevailing-wage entry the determination's wage,
#                            fringe total, plan credit and cash in lieu.
#                            Weekly reports read these and the stub.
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
    UniqueConstraint,
    func,
)

from app.database import Base

# Who the company is on the project
CERTIFIED_ROLES = ("prime", "sub")
# How the fringe benefits were paid, as the Statement of Compliance says
FRINGE_CHOICES = ("plans", "cash", "exceptions")
# How a frozen entry was paid: from a union sheet, at a determination's
# wage (an employee with no home local), or at the employee's own rate
ENTRY_KINDS = ("union", "prevailing", "own_rate")


class CertifiedPayrollJob(Base):
    __tablename__ = "certified_payroll_jobs"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    required = Column(Boolean, nullable=False, default=True)
    project_name = Column(String(200), nullable=True)
    project_location = Column(Text, nullable=True)
    project_number = Column(String(100), nullable=True)
    awarding_party = Column(String(200), nullable=True)
    role = Column(String(8), nullable=False, default="prime")
    first_week_ending = Column(Date, nullable=False)
    determination_local_id = Column(
        Integer, ForeignKey("union_locals.id"), nullable=True
    )
    signer_name = Column(String(120), nullable=True)
    signer_title = Column(String(120), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CertifiedPayrollReport(Base):
    __tablename__ = "certified_payroll_reports"
    __table_args__ = (
        UniqueConstraint("job_id", "week_ending", name="uq_certified_payroll_week"),
    )

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(
        Integer,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    week_ending = Column(Date, nullable=False)
    payroll_number = Column(Integer, nullable=False)
    signer_name = Column(String(120), nullable=True)
    signer_title = Column(String(120), nullable=True)
    fringe_choice = Column(String(12), nullable=False, default="plans")
    # [{"classification": "...", "explanation": "..."}]
    exceptions_json = Column(Text, nullable=True)
    remarks = Column(Text, nullable=True)
    printed_at = Column(DateTime(timezone=True), nullable=True)
    printed_digest = Column(String(64), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class CertifiedPayrollClass(Base):
    __tablename__ = "certified_payroll_classes"
    __table_args__ = (
        UniqueConstraint("employee_id", "job_id", name="uq_certified_payroll_class"),
    )

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(
        Integer,
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    job_id = Column(Integer, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    classification = Column(String(120), nullable=True)
    determination_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )


class PrevailingPlanCredit(Base):
    __tablename__ = "prevailing_plan_credits"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(
        Integer,
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    hourly_credit = Column(Numeric(12, 4), nullable=False, default=0)
    note = Column(Text, nullable=True)


class PayStubCertifiedEntry(Base):
    __tablename__ = "pay_stub_certified_entries"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    time_entry_id = Column(
        Integer,
        ForeignKey("time_entries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True, index=True)
    work_date = Column(Date, nullable=False)
    kind = Column(String(12), nullable=False, default="own_rate")
    local_id = Column(Integer, ForeignKey("union_locals.id"), nullable=True)
    local_name = Column(String(120), nullable=True)
    sheet_id = Column(Integer, ForeignKey("union_rate_sheets.id"), nullable=True)
    sheet_label = Column(String(120), nullable=True)
    classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    classification_name = Column(String(120), nullable=True)
    # the home local's classification the union funds were charged at
    fund_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    second_wage = Column(Boolean, nullable=False, default=False)
    hours_regular = Column(Numeric(10, 2), nullable=False, default=0)
    hours_overtime = Column(Numeric(10, 2), nullable=False, default=0)
    hours_doubletime = Column(Numeric(10, 2), nullable=False, default=0)
    # the straight-time rate paid for these hours
    rate = Column(Numeric(12, 4), nullable=False, default=0)
    own_rate = Column(Numeric(12, 4), nullable=True)
    # prevailing wage: the determination's wage and its fringes per hour,
    # the employee's plan credit, and the cash paid in lieu per hour
    determination_wage = Column(Numeric(12, 4), nullable=True)
    fringe_rate = Column(Numeric(12, 4), nullable=True)
    plan_credit = Column(Numeric(12, 4), nullable=True)
    cash_fringe_rate = Column(Numeric(12, 4), nullable=True)
    # a union entry: what the sheet's options added to it. The premiums per
    # hour on its hours (named), the straight-time hours paid to reach the
    # daily minimum when the day's main work was this entry (paid, not
    # worked), and its day's allowances (taxable, and not taxable) when it
    # was the first entry that day to choose them
    premium_rate = Column(Numeric(12, 4), nullable=True)
    premium_names = Column(String(200), nullable=True)
    minimum_hours = Column(Numeric(10, 2), nullable=True)
    allowance_taxable = Column(Numeric(12, 2), nullable=True)
    allowance_other = Column(Numeric(12, 2), nullable=True)
