# ============================================================================
# Payroll — employee records, pay runs, withholding calculations
# Feature 17 / Tier 1: modern (2020+) W-4, per-employee pay frequency,
# employee + employer side tax capture on each stub.
# ============================================================================

import enum
import hashlib

from sqlalchemy import (
    Column,
    Integer,
    String,
    Date,
    Numeric,
    DateTime,
    Text,
    Enum,
    Boolean,
    ForeignKey,
    Index,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base


def portal_token_digest(token: str) -> str:
    """What the portal looks a self-service link up by: its SHA-256. The
    link is 32 random URL-safe characters, so the digest can't be reversed
    by guessing."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class PayType(str, enum.Enum):
    SALARY = "salary"
    HOURLY = "hourly"


class FilingStatus(str, enum.Enum):
    # Maps to the three checkboxes on the 2020+ Form W-4, Step 1(c).
    SINGLE = "single"  # Single or Married filing separately
    MARRIED = "married"  # Married filing jointly
    HEAD_OF_HOUSEHOLD = "head_of_household"


class PayFrequency(str, enum.Enum):
    WEEKLY = "weekly"
    BIWEEKLY = "biweekly"
    SEMI_MONTHLY = "semi_monthly"
    MONTHLY = "monthly"


# Number of pay periods in a year for each frequency. Drives both the salary
# divisor and the annualization factor in the withholding math.
PERIODS_PER_YEAR = {
    PayFrequency.WEEKLY: 52,
    PayFrequency.BIWEEKLY: 26,
    PayFrequency.SEMI_MONTHLY: 24,
    PayFrequency.MONTHLY: 12,
}


def periods_per_year(freq) -> int:
    """Resolve a PayFrequency (or its string value) to pay periods per year."""
    if isinstance(freq, PayFrequency):
        return PERIODS_PER_YEAR[freq]
    try:
        return PERIODS_PER_YEAR[PayFrequency(freq)]
    except (ValueError, KeyError):
        return 26


class PayRunStatus(str, enum.Enum):
    DRAFT = "draft"
    PROCESSED = "processed"
    VOID = "void"


class PayRunType(str, enum.Enum):
    REGULAR = "regular"
    OFF_CYCLE = "off_cycle"
    BONUS = "bonus"


class EmployeeRole(str, enum.Enum):
    ADMIN = "admin"
    MANAGER = "manager"
    EMPLOYEE = "employee"


class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    first_name = Column(String(100), nullable=False)
    last_name = Column(String(100), nullable=False)
    # The company's own number for the employee (2.33.1): typed by the
    # company, never made up by SlowBooks Pro and never a Social Security
    # number (app.services.employee_number checks it). Optional; unique
    # among employees when given, compared without regard to case (the
    # index uq_employees_employee_number_lower, below the class).
    employee_number = Column(String(20), nullable=True)
    ssn_last_four = Column(String(4), nullable=True)
    # The full Social Security number (#1654), for the documents that must
    # carry it: fund reports and year-end wage forms. Encrypted with the
    # payroll key the way a direct-deposit account number is
    # (app.services.encryption; the key is kept outside the database), and
    # read only through app.services.employee_ssn, which writes an audit row
    # for every read. Never part of an API answer: the API says
    # `has_full_ssn` and the last four. `ssn_last_four` is kept in step with
    # it. An audit snapshot shows this column as changed, never its value
    # (the `_enc` suffix, app.services.audit_redaction).
    ssn_enc = Column(Text, nullable=True)
    # The password that locks this employee's emailed pay stubs (#1950).
    # "default": the company-wide rule, formed from the last name and the
    # last four (app.services.stub_password). "own": a password an
    # administrator set for this employee, kept in stub_password_enc,
    # encrypted with the payroll key the way ssn_enc is and read only by
    # that module to lock a PDF. Never part of an API answer (the API says
    # `has_stub_password`), never shown again once saved, and an audit
    # snapshot says the column changed, never its value (the `_enc` suffix).
    stub_password_mode = Column(
        String(10), nullable=False, default="default", server_default="default"
    )
    stub_password_enc = Column(Text, nullable=True)
    pay_type = Column(Enum(PayType), default=PayType.HOURLY)
    pay_rate = Column(Numeric(15, 2), default=0)  # hourly rate or annual salary
    pay_frequency = Column(Enum(PayFrequency), default=PayFrequency.BIWEEKLY)
    filing_status = Column(Enum(FilingStatus), default=FilingStatus.SINGLE)

    # --- 2020+ Form W-4 (the redesign removed "allowances" entirely) ---
    multiple_jobs = Column(Boolean, default=False)  # Step 2(c) checkbox
    dependents_amount = Column(
        Numeric(15, 2), default=0
    )  # Step 3 ($2000/child + $500/other)
    other_income_annual = Column(Numeric(15, 2), default=0)  # Step 4(a)
    deductions_annual = Column(Numeric(15, 2), default=0)  # Step 4(b)
    extra_withholding = Column(Numeric(15, 2), default=0)  # Step 4(c) per pay period

    address1 = Column(String(200), nullable=True)
    address2 = Column(String(200), nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(50), nullable=True)
    zip = Column(String(20), nullable=True)

    # Tax situs — which state's withholding engine applies. Defaults to the
    # mailing-address state when unset (see schema/route logic).
    work_state = Column(String(2), nullable=True)
    # State of residence — drives reciprocity (withhold for the residence
    # state instead of the work state when an agreement exists).
    residence_state = Column(String(2), nullable=True)
    # Workers' comp / WA L&I risk classification code.
    wc_class_code = Column(String(20), nullable=True)
    # State W-4: allowances / exemptions claimed on the state certificate
    # (IL-W-4 line 1, MI-W4, VA-4 ...), extra per-period state withholding,
    # an elected rate for percentage states (Arizona A-4), and a flat local
    # (county / city / school district) rate in percent where the state
    # requires one (IN, MD, OH, PA, MI cities ...).
    state_allowances = Column(Integer, nullable=False, default=0)
    state_extra_withholding = Column(Numeric(15, 2), nullable=False, default=0)
    state_rate_override = Column(Numeric(6, 3), nullable=True)
    local_tax_rate = Column(Numeric(6, 3), nullable=True)
    # Local tax jurisdictions (#1691, app/models/local_tax.py): where the
    # employee lives and where the work is. With either one set, local tax is
    # figured from the jurisdictions and local_tax_rate is not used; with
    # neither, local_tax_rate is used as it always was.
    resident_tax_jurisdiction_id = Column(
        Integer, ForeignKey("local_tax_jurisdictions.id"), nullable=True, index=True
    )
    work_tax_jurisdiction_id = Column(
        Integer, ForeignKey("local_tax_jurisdictions.id"), nullable=True, index=True
    )
    # Exempt from the Local Services Tax, and why (LST_EXEMPT_REASONS)
    lst_exempt = Column(Boolean, nullable=False, default=False, server_default=false())
    lst_exempt_reason = Column(String(20), nullable=True)
    # A more than 2% shareholder of the S corporation, or family counted as
    # one (#1729): who an earnings type "for shareholders only" may be paid to
    scorp_shareholder = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    # Job costing: loaded hourly cost (blank = pay rate; salary / 2080) and a
    # burden % that overrides the labor cost type's
    cost_rate = Column(Numeric(15, 2), nullable=True)
    burden_pct = Column(Numeric(6, 2), nullable=True)
    # Benefits engine: the group (template) whose benefit codes apply to
    # this employee unless an EmployeeBenefit assignment overrides them.
    employee_group_id = Column(
        Integer, ForeignKey("employee_groups.id"), nullable=True, index=True
    )
    # Union payroll (#1654): the home local and the classification the
    # employee works in by default. Pay runs take the wage and the funds
    # from the local's sheet in force (app/models/union_payroll.py).
    union_local_id = Column(
        Integer, ForeignKey("union_locals.id"), nullable=True, index=True
    )
    union_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True, index=True
    )
    # The member's number with the union, as fund reports print it (#1654,
    # piece 3); optional text, shown on the form only with the switch on.
    union_member_number = Column(String(40), nullable=True)
    # Hours credited toward the next apprentice step (#1654, a sheet with
    # "apprentice steps advance by hours"): a starting figure the user types,
    # then each processed pay run adds the hours worked in the home
    # classification.
    union_step_hours = Column(Numeric(10, 2), nullable=True)

    hire_date = Column(Date, nullable=True)
    is_active = Column(Boolean, default=True)
    notes = Column(Text, nullable=True)

    # HR / self-service (Tier 3)
    email = Column(String(200), nullable=True)
    role = Column(Enum(EmployeeRole), default=EmployeeRole.EMPLOYEE)
    manager_id = Column(Integer, ForeignKey("employees.id"), nullable=True)
    # Secret used for token-based access to the self-service portal — the same
    # pattern as the public invoice-payment page. The companion timestamps
    # cap the blast radius if a URL leaks: tokens expire after 90 days of
    # inactivity (last_used rolls forward on every authenticated request) or
    # 1 year hard. Rotating the token via POST /api/employees/{id}/portal-token
    # bumps both columns to 'now' + the windows.
    #
    # The token is never kept as issued. A copy of the company file, or a
    # backup, held every employee's working link, and a link signs in as that
    # employee, the bank account their pay goes to included. The portal looks
    # a link up by its SHA-256 (portal_token_hash); the copy an administrator
    # can show again is encrypted with the payroll key (portal_token_enc),
    # which is kept outside the database. `portal_token` is the property
    # below. The "portal_token" column held the link as issued before 2.18.0
    # (migration e2b7c4d9a1f3 moved each one over) and stays empty.
    portal_token_retired = Column(
        "portal_token", String(64), nullable=True, unique=True
    )
    portal_token_hash = Column(String(64), nullable=True, unique=True, index=True)
    portal_token_enc = Column(Text, nullable=True)
    portal_token_last_used = Column(DateTime(timezone=True), nullable=True)
    portal_token_expires_at = Column(DateTime(timezone=True), nullable=True)
    # E-Verify case tracking. The actual federal E-Verify system is a
    # separate vendor-gated enrollment, so this is a record-keeping shim:
    # an operator who submits a case via the official portal (or via a
    # third-party service like Equifax) records the case number + status
    # here so it lives next to the employee for audit and DHS inspection.
    everify_case_number = Column(String(30), nullable=True)
    # Status mirrors the official E-Verify lifecycle:
    #   not_submitted, pending, photo_match_required, tnc (tentative
    #   non-confirmation), employment_authorized, final_non_confirmation,
    #   case_closed
    everify_status = Column(String(30), nullable=True)
    everify_submitted_at = Column(DateTime(timezone=True), nullable=True)
    everify_closed_at = Column(DateTime(timezone=True), nullable=True)
    everify_notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    pay_stubs = relationship("PayStub", back_populates="employee")
    bank_accounts = relationship(
        "EmployeeBankAccount",
        back_populates="employee",
        cascade="all, delete-orphan",
    )
    employee_group = relationship("EmployeeGroup")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def has_full_ssn(self) -> bool:
        """Whether a full Social Security number is on file (never the number)."""
        return bool(self.ssn_enc)

    @property
    def has_stub_password(self) -> bool:
        """Whether a pay stub password of the employee's own is on file
        (never the password)."""
        return bool(self.stub_password_enc)

    @property
    def portal_token(self) -> str | None:
        """The self-service link's token, decrypted for an administrator to
        copy; None when there is none, or when it was saved under a payroll
        key this install no longer has (the link itself still works)."""
        if not self.portal_token_enc:
            return None
        from app.services.encryption import decrypt

        return decrypt(self.portal_token_enc)

    @portal_token.setter
    def portal_token(self, token: str | None) -> None:
        from app.services.encryption import encrypt

        self.portal_token_hash = portal_token_digest(token) if token else None
        self.portal_token_enc = encrypt(token) if token else None


# An employee number belongs to one employee, whatever its case: "a-7" and
# "A-7" are the same number. Blank is NULL, and any number of employees may
# have none.
Index(
    "uq_employees_employee_number_lower",
    func.lower(Employee.employee_number),
    unique=True,
)


class PayRun(Base):
    __tablename__ = "pay_runs"

    id = Column(Integer, primary_key=True, index=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    pay_date = Column(Date, nullable=False)
    status = Column(Enum(PayRunStatus), default=PayRunStatus.DRAFT)
    run_type = Column(Enum(PayRunType), default=PayRunType.REGULAR)

    total_gross = Column(Numeric(15, 2), default=0)
    total_net = Column(Numeric(15, 2), default=0)
    total_taxes = Column(Numeric(15, 2), default=0)
    total_employer_taxes = Column(Numeric(15, 2), default=0)
    # Employer-paid benefits (company cost, not withheld from anyone)
    total_employer_benefits = Column(Numeric(15, 2), default=0)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    # The Job Cost Entry that distributed this run's actual labor burden
    # to jobs (labor cost type burden_method = "payroll")
    burden_job_cost_id = Column(Integer, ForeignKey("job_costs.id"), nullable=True)
    # Set on a draft when an employee's opening YTD (#433) changed after the
    # draft was figured: its wage bases came from the old figures, so it is
    # not processed until it is figured again.
    stale_reason = Column(String(500), nullable=True)
    # The states a person chose to figure with an earlier year's tables
    # because SlowBooks Pro had none of the pay date's year for them
    # (#1590): "ID:2026,IL:2026". None when every state used its own year's.
    prior_state_tables = Column(String(200), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    transaction = relationship("Transaction", foreign_keys=[transaction_id])
    stubs = relationship(
        "PayStub", back_populates="pay_run", cascade="all, delete-orphan"
    )


class PayStub(Base):
    __tablename__ = "pay_stubs"

    id = Column(Integer, primary_key=True, index=True)
    pay_run_id = Column(
        Integer, ForeignKey("pay_runs.id", ondelete="CASCADE"), nullable=False
    )
    employee_id = Column(
        Integer, ForeignKey("employees.id"), nullable=False, index=True
    )

    # Hours — total kept for backwards compatibility, plus the itemized split
    # that overtime law and pay-stub disclosure rules require.
    hours = Column(Numeric(10, 2), default=0)
    regular_hours = Column(Numeric(10, 2), default=0)
    overtime_hours = Column(Numeric(10, 2), default=0)
    doubletime_hours = Column(Numeric(10, 2), default=0)

    gross_pay = Column(Numeric(15, 2), default=0)

    # Employee-side withholding
    federal_tax = Column(Numeric(15, 2), default=0)
    state_tax = Column(Numeric(15, 2), default=0)  # state income tax
    state_other_employee = Column(
        Numeric(15, 2), default=0
    )  # WA PFML/Cares, SDI, PFL...
    ss_tax = Column(Numeric(15, 2), default=0)  # Social Security 6.2% (employee)
    medicare_tax = Column(Numeric(15, 2), default=0)  # Medicare 1.45% + 0.9% addl
    pretax_deductions = Column(Numeric(15, 2), default=0)
    posttax_deductions = Column(Numeric(15, 2), default=0)
    garnishments = Column(Numeric(15, 2), default=0)
    # Non-taxable accountable-plan reimbursements — added to the check but not
    # part of gross wages and not taxed.
    reimbursements = Column(Numeric(15, 2), default=0)
    net_pay = Column(Numeric(15, 2), default=0)

    # Work-location state for this stub (multi-state employees) — drives SUTA
    # situs and state withholding independently of the employee's home state.
    work_state = Column(String(2), nullable=True)

    # Employer-side taxes (not withheld from the employee — company expense)
    employer_ss_tax = Column(Numeric(15, 2), default=0)
    employer_medicare_tax = Column(Numeric(15, 2), default=0)
    futa_tax = Column(Numeric(15, 2), default=0)
    suta_tax = Column(Numeric(15, 2), default=0)
    state_other_employer = Column(Numeric(15, 2), default=0)  # WA PFML employer, L&I...
    # Employer-paid benefit contributions for this stub (sum of the
    # PayStubBenefit employer amounts)
    employer_benefits = Column(Numeric(15, 2), default=0)

    # JSON blob with the fully itemized line-by-line breakdown, used to render
    # pay stubs and tax forms without re-running the calculator.
    detail_json = Column(Text, nullable=True)

    pay_run = relationship("PayRun", back_populates="stubs")
    employee = relationship("Employee", back_populates="pay_stubs")
    # Posted-run snapshot of every benefit code resolved for this stub
    benefits = relationship(
        "PayStubBenefit",
        back_populates="pay_stub",
        cascade="all, delete-orphan",
        order_by="PayStubBenefit.sequence",
    )
    # Union payroll (#1654): the wages paid and the funds charged from a
    # rate sheet, frozen with the stub (empty for every other stub)
    union_wages = relationship(
        "PayStubUnionWage",
        back_populates="pay_stub",
        cascade="all, delete-orphan",
        order_by="PayStubUnionWage.sort_order",
    )
    union_funds = relationship(
        "PayStubUnionFund",
        back_populates="pay_stub",
        cascade="all, delete-orphan",
        order_by="PayStubUnionFund.sort_order",
    )
    # Earnings types (#1690): the lines of the company's own pay items, in
    # gross_pay, frozen with the stub (empty for every other stub)
    earnings = relationship(
        "PayStubEarning",
        back_populates="pay_stub",
        cascade="all, delete-orphan",
        order_by="PayStubEarning.sort_order",
    )
    # Local taxes figured from jurisdictions (#1691), frozen with the stub:
    # the earned income tax row, then the Local Services Tax row (empty for
    # every other stub)
    local_taxes = relationship(
        "PayStubLocalTax",
        back_populates="pay_stub",
        cascade="all, delete-orphan",
        order_by="PayStubLocalTax.kind",
    )
