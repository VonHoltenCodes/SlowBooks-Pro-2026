# ============================================================================
# Union payroll, piece 1 (#1654): the locals, their classifications and
# funds, and the dated rate sheets entered the way a local prints them.
#
# SlowBooks Pro ships no local's numbers. A company enters its own sheet.
#
# Stable per local (they outlive any one sheet, so an employee's
# classification survives a new sheet):
#   UnionLocal           the local: union, number, trade, and whether the
#                        company belongs to the contractor association
#                        (some charges apply only then).
#   UnionClassification  a row of the sheet: journeyman, foreman, an
#                        apprentice step, an equipment group.
#   UnionFund            a column of the sheet: health and welfare, pension,
#                        dues, vacation. Who pays it, what it is charged on,
#                        which fund office is paid, and its accounts.
#
# Dated per sheet:
#   UnionRateSheet       one sheet of a local, in force from a date (and an
#                        hour, for an agreement that starts mid-week) to a
#                        date or open. Carries the per-union options, a set
#                        of named switches validated against the one
#                        registry in app/services/union_sheets.py.
#   UnionWageRow         a classification's wage on the sheet: an amount, a
#                        percent of another classification, or dollars over
#                        another; an optional second wage for shift work;
#                        an optional "advance after N hours" step.
#   UnionFundRate        a cell: a fund's rate for a classification on the
#                        sheet. No classification = the fund's default for
#                        every classification on the sheet.
#   UnionSheetExtra      per-hour premiums and daily allowances.
#
# Pay runs (piece 2) and fund reports (piece 3) read these.
#
# Piece 2, what a pay stub was paid and charged from the sheets, frozen when
# the run is figured (as PayStubBenefit is) and kept with a void run (whose
# status leaves it out of every total):
#   PayStubUnionWage     the hours paid at one wage: the local and sheet the
#                        wage came from, the classification, the regular,
#                        overtime and double-time hours, the wage and the
#                        amount.
#   PayStubUnionFund     one fund charged for one classification on one home
#                        sheet: hours worked, hours reported to the fund,
#                        the base, the rate and flat part, the employee's and
#                        the employer's amounts, and for a flat monthly fund
#                        the month it charged (charge_month, "YYYY-MM").
#
# Piece 3, the fund reports:
#   UnionFundOfficeAccount  the company's account number with a fund office
#                           for one local, printed on the report.
#   A fund report reads only the frozen stub lines above.
#
# Each fund owns a managed benefit code (UnionFund.benefit_code_id), kept in
# step with the fund by app/services/union_pay.py, so a fund's amounts post,
# accumulate, route to jobs and are remitted by the benefits engine.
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
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base

CLASSIFICATION_KINDS = (
    "journeyman",
    "foreman",
    "general_foreman",
    "apprentice",
    "other",
)
# Who pays a fund: the employer on top of wages, the member by deduction, or
# taxed as wages and then deducted and sent to the fund (vacation funds).
FUND_PAID_BY = ("employer", "member", "taxed_then_deducted")
# What a fund is charged on. hours_paid weights overtime hours by their
# multiplier; the percent bases are percents of gross or of the straight-time
# rate; flat_monthly is an amount per member per month.
FUND_BASES = (
    "hours_worked",
    "hours_paid",
    "percent_gross",
    "percent_straight_rate",
    "flat_monthly",
)
PERCENT_BASES = ("percent_gross", "percent_straight_rate")
BURDEN_ROUTINGS = ("fringe_pool", "job_burden")
WAGE_METHODS = ("amount", "percent_of", "dollars_over")
EXTRA_KINDS = ("premium_per_hour", "daily_allowance")
# A local is a union local or a prevailing wage determination (piece 5)
LOCAL_KINDS = ("union", "prevailing_wage")


class UnionLocal(Base):
    __tablename__ = "union_locals"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, unique=True)
    union_name = Column(String(200), nullable=True)
    local_number = Column(String(40), nullable=True)
    trade = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    # The company belongs to the local's contractor association: charges
    # marked "association members only" apply.
    association_member = Column(Boolean, nullable=False, default=False)
    is_active = Column(Boolean, nullable=False, default=True)
    # Piece 5: "union" (a union local) or "prevailing_wage" (a wage
    # determination entered as a rate sheet: its classifications, wages
    # and fringe amounts as funds). Only the wording and who it pays differ.
    kind = Column(String(20), nullable=False, default="union", server_default="union")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    classifications = relationship(
        "UnionClassification",
        back_populates="local",
        cascade="all, delete-orphan",
        order_by="(UnionClassification.sort_order, UnionClassification.id)",
    )
    funds = relationship(
        "UnionFund",
        back_populates="local",
        cascade="all, delete-orphan",
        order_by="(UnionFund.sort_order, UnionFund.id)",
    )
    sheets = relationship(
        "UnionRateSheet",
        back_populates="local",
        cascade="all, delete-orphan",
        order_by="UnionRateSheet.effective_from",
    )


class UnionClassification(Base):
    __tablename__ = "union_classifications"
    __table_args__ = (
        UniqueConstraint("local_id", "name", name="uq_union_classification_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    local_id = Column(
        Integer,
        ForeignKey("union_locals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(120), nullable=False)
    kind = Column(String(20), nullable=False, default="journeyman")
    sort_order = Column(Integer, nullable=False, default=100)
    is_active = Column(Boolean, nullable=False, default=True)

    local = relationship("UnionLocal", back_populates="classifications")


class UnionFund(Base):
    __tablename__ = "union_funds"
    __table_args__ = (UniqueConstraint("local_id", "name", name="uq_union_fund_name"),)

    id = Column(Integer, primary_key=True, index=True)
    local_id = Column(
        Integer,
        ForeignKey("union_locals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(120), nullable=False)
    paid_by = Column(String(24), nullable=False, default="employer")
    basis = Column(String(24), nullable=False, default="hours_worked")
    # For a percent basis: which earnings count toward it
    percent_includes_foreman_premium = Column(Boolean, nullable=False, default=True)
    percent_includes_vacation = Column(Boolean, nullable=False, default=True)
    # The fund office paid; several funds may share one
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    # GL mapping, as a benefit code has it
    expense_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    liability_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    burden_routing = Column(String(12), nullable=False, default="fringe_pool")
    # Charged only when the company belongs to the contractor association
    association_only = Column(Boolean, nullable=False, default=False)
    # The member chooses (#1654, the options piece): a member-paid fund each
    # employee has on or off (off unless chosen, EmployeeUnionFundChoice).
    member_chooses = Column(Boolean, nullable=False, default=False)
    sort_order = Column(Integer, nullable=False, default=100)
    is_active = Column(Boolean, nullable=False, default=True)
    # The benefit code the pay run posts this fund through (piece 2): made
    # and kept in step with the fund, never edited on the Benefits page.
    benefit_code_id = Column(Integer, ForeignKey("benefit_codes.id"), nullable=True)

    local = relationship("UnionLocal", back_populates="funds")
    vendor = relationship("Vendor")
    expense_account = relationship("Account", foreign_keys=[expense_account_id])
    liability_account = relationship("Account", foreign_keys=[liability_account_id])


class UnionRateSheet(Base):
    __tablename__ = "union_rate_sheets"

    id = Column(Integer, primary_key=True, index=True)
    local_id = Column(
        Integer,
        ForeignKey("union_locals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    label = Column(String(120), nullable=False)
    effective_from = Column(Date, nullable=False)
    # An agreement that starts mid-week at a set hour; NULL = the whole day
    effective_from_time = Column(Time, nullable=True)
    effective_to = Column(Date, nullable=True)
    counties = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    # The per-union options, a JSON object of the switches turned on. The
    # names and their checks are the registry in app/services/union_sheets.py,
    # so a new option needs no migration.
    options_json = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    local = relationship("UnionLocal", back_populates="sheets")
    wages = relationship(
        "UnionWageRow",
        back_populates="sheet",
        cascade="all, delete-orphan",
        foreign_keys="UnionWageRow.sheet_id",
    )
    fund_rates = relationship(
        "UnionFundRate", back_populates="sheet", cascade="all, delete-orphan"
    )
    extras = relationship(
        "UnionSheetExtra",
        back_populates="sheet",
        cascade="all, delete-orphan",
        order_by="(UnionSheetExtra.sort_order, UnionSheetExtra.id)",
    )


class UnionWageRow(Base):
    __tablename__ = "union_wage_rows"
    __table_args__ = (
        UniqueConstraint("sheet_id", "classification_id", name="uq_union_wage_row"),
    )

    id = Column(Integer, primary_key=True, index=True)
    sheet_id = Column(
        Integer,
        ForeignKey("union_rate_sheets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=False
    )
    # amount: `value` is dollars; percent_of: `value` percent of the base
    # classification's wage; dollars_over: the base's wage plus `value`.
    method = Column(String(16), nullable=False, default="amount")
    value = Column(Numeric(12, 4), nullable=False, default=0)
    base_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    # A second wage for shift or off-hours work, in dollars. NULL on a row
    # figured from another: the same method on the base's second wage.
    second_wage = Column(Numeric(12, 4), nullable=True)
    # Apprentice steps: after this many hours, the classification to move to
    advance_after_hours = Column(Numeric(10, 2), nullable=True)
    advance_to_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )

    sheet = relationship("UnionRateSheet", back_populates="wages")
    classification = relationship(
        "UnionClassification", foreign_keys=[classification_id]
    )


class UnionFundRate(Base):
    __tablename__ = "union_fund_rates"

    id = Column(Integer, primary_key=True, index=True)
    sheet_id = Column(
        Integer,
        ForeignKey("union_rate_sheets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fund_id = Column(Integer, ForeignKey("union_funds.id"), nullable=False, index=True)
    # NULL = the fund's default for every classification on the sheet
    classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    # Dollars per hour, percent, or dollars per month, by the fund's basis
    rate = Column(Numeric(12, 4), nullable=False, default=0)
    # A fund made of two parts: the rate above plus this flat amount per hour
    flat_amount = Column(Numeric(12, 4), nullable=True)
    # Charged at the overtime multiplier for this classification
    at_overtime_multiplier = Column(Boolean, nullable=False, default=False)

    sheet = relationship("UnionRateSheet", back_populates="fund_rates")


class UnionSheetExtra(Base):
    __tablename__ = "union_sheet_extras"

    id = Column(Integer, primary_key=True, index=True)
    sheet_id = Column(
        Integer,
        ForeignKey("union_rate_sheets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = Column(String(120), nullable=False)
    kind = Column(String(20), nullable=False, default="premium_per_hour")
    amount = Column(Numeric(12, 4), nullable=False, default=0)
    taxable = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=100)

    sheet = relationship("UnionRateSheet", back_populates="extras")


class PayStubUnionWage(Base):
    __tablename__ = "pay_stub_union_wages"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Where the wage came from: the local whose area the work was in
    local_id = Column(Integer, ForeignKey("union_locals.id"), nullable=True)
    local_name = Column(String(120), nullable=False)
    sheet_id = Column(Integer, ForeignKey("union_rate_sheets.id"), nullable=True)
    sheet_label = Column(String(120), nullable=False)
    classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    classification_name = Column(String(120), nullable=False)
    # Paid at the row's second wage (shift or off-hours work)
    second_wage = Column(Boolean, nullable=False, default=False)
    wage = Column(Numeric(12, 4), nullable=False, default=0)
    hours_regular = Column(Numeric(10, 2), nullable=False, default=0)
    hours_overtime = Column(Numeric(10, 2), nullable=False, default=0)
    hours_doubletime = Column(Numeric(10, 2), nullable=False, default=0)
    amount = Column(Numeric(15, 2), nullable=False, default=0)
    sort_order = Column(Integer, nullable=False, default=0)
    # What the line pays (the options piece): NULL = hours worked at the
    # wage; "minimum" = hours added to reach the sheet's daily minimum, at
    # straight time; "premium" = a sheet extra per hour (extra_name, the
    # premium in `wage`); "allowance" = a daily allowance (extra_name, the
    # amount a day in `wage`, the days, and whether it is taxable).
    line_kind = Column(String(16), nullable=True)
    extra_name = Column(String(120), nullable=True)
    taxable = Column(Boolean, nullable=True)
    days = Column(Integer, nullable=True)
    # The home local's classification the funds were charged at for these
    # hours (piece 3): the line's own for work in the home local, the
    # employee's home classification for work in another local's area. The
    # fund report puts the wages on that row.
    fund_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )

    pay_stub = relationship("PayStub", back_populates="union_wages")


class PayStubUnionFund(Base):
    __tablename__ = "pay_stub_union_funds"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fund_id = Column(Integer, ForeignKey("union_funds.id"), nullable=True, index=True)
    fund_name = Column(String(120), nullable=False)
    benefit_code_id = Column(Integer, ForeignKey("benefit_codes.id"), nullable=True)
    # The home local and its sheet the fund was charged from
    local_id = Column(Integer, ForeignKey("union_locals.id"), nullable=True)
    local_name = Column(String(120), nullable=False)
    sheet_id = Column(Integer, ForeignKey("union_rate_sheets.id"), nullable=True)
    sheet_label = Column(String(120), nullable=False)
    # The classification whose cell gave the rate
    classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    classification_name = Column(String(120), nullable=False)
    paid_by = Column(String(24), nullable=False)
    basis = Column(String(24), nullable=False)
    hours_worked = Column(Numeric(10, 2), nullable=False, default=0)
    # Hours as the fund counts them (overtime weighted where it says so)
    hours_reported = Column(Numeric(10, 2), nullable=False, default=0)
    # What the rate was applied to: hours, dollars for a percent, 1 month
    base = Column(Numeric(15, 2), nullable=False, default=0)
    rate = Column(Numeric(12, 4), nullable=False, default=0)
    flat_amount = Column(Numeric(12, 4), nullable=True)
    employee_amount = Column(Numeric(15, 2), nullable=False, default=0)
    employer_amount = Column(Numeric(15, 2), nullable=False, default=0)
    # The member's amount as the sheet figured it, kept when the pay run
    # took less because the check had not enough left after taxes and
    # garnishments (piece 3); NULL when the full amount was withheld.
    # employee_amount is what was withheld, and ties to the stub's benefit
    # line and the liability posted.
    employee_amount_figured = Column(Numeric(15, 2), nullable=True)
    # A flat monthly fund: the month (of the run's pay date) it charged
    charge_month = Column(String(7), nullable=True, index=True)
    sort_order = Column(Integer, nullable=False, default=0)

    pay_stub = relationship("PayStub", back_populates="union_funds")


class UnionFundOfficeAccount(Base):
    """The company's account number with a fund office for one local
    (piece 3): printed on that local's fund reports to the office. One per
    local and fund office (vendor)."""

    __tablename__ = "union_fund_office_accounts"
    __table_args__ = (
        UniqueConstraint("local_id", "vendor_id", name="uq_union_fund_office_account"),
    )

    id = Column(Integer, primary_key=True, index=True)
    local_id = Column(
        Integer,
        ForeignKey("union_locals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=False)
    account_number = Column(String(60), nullable=True)


# Piece 4, the labor rate sheet for change orders:
#   UnionLaborRateSetup  a named set of the contractor's own burden figures
#                        (payroll tax percents, workers' compensation,
#                        liability insurance, added lines, overhead and
#                        profit), one per general contractor or per year,
#                        with one default. The labor rate sheet is figured
#                        from a rate sheet and a setup
#                        (app/services/union_labor_rate.py); the setup
#                        remembers the rate sheet it was last printed from.
LABOR_GL_BASES = ("wages", "wages_fringes")
LABOR_PROFIT_BASES = ("subtotal", "subtotal_overhead")


class UnionLaborRateSetup(Base):
    __tablename__ = "union_labor_rate_setups"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False, unique=True)
    is_default = Column(Boolean, nullable=False, default=False)
    # Printed as "Prepared for" unless the sheet is given another
    prepared_for = Column(String(200), nullable=True)
    # Payroll taxes, each a percent of the taxable wage in each column
    ss_percent = Column(Numeric(8, 4), nullable=False, default=0)
    medicare_percent = Column(Numeric(8, 4), nullable=False, default=0)
    futa_percent = Column(Numeric(8, 4), nullable=False, default=0)
    suta_percent = Column(Numeric(8, 4), nullable=False, default=0)
    # Workers' compensation: percent of wages (per $100 of payroll); the
    # premium part of overtime pay counted only when ticked. Overrides per
    # classification: JSON {"<classification id>": {"percent": "..",
    # "code": ".."}}.
    wc_percent = Column(Numeric(8, 4), nullable=False, default=0)
    wc_include_overtime_premium = Column(Boolean, nullable=False, default=False)
    wc_overrides_json = Column(Text, nullable=True)
    # General liability insurance: percent of wages, or of wages plus fringes
    gl_percent = Column(Numeric(8, 4), nullable=False, default=0)
    gl_base = Column(String(16), nullable=False, default="wages")
    # Lines the contractor adds (small tools, safety, bonds): a JSON list of
    # {"name", "kind": "per_hour"|"percent", "amount", "base":
    # "base_wage"|"wages_fringes"|"subtotal", "scales": bool}
    extra_lines_json = Column(Text, nullable=True)
    overhead_percent = Column(Numeric(8, 4), nullable=False, default=0)
    profit_percent = Column(Numeric(8, 4), nullable=False, default=0)
    profit_base = Column(String(20), nullable=False, default="subtotal")
    notes = Column(Text, nullable=True)
    # The rate sheet a labor rate sheet was last printed or saved from with
    # this setup (the label kept: a sheet can be deleted later)
    last_sheet_id = Column(Integer, nullable=True)
    last_sheet_label = Column(String(120), nullable=True)
    last_local_name = Column(String(120), nullable=True)
    last_printed_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class EmployeeUnionFundChoice(Base):
    """A member-chosen fund turned on for one employee (the options piece):
    the pay run takes a fund marked `member_chooses` only for an employee
    with a row here."""

    __tablename__ = "employee_union_fund_choices"
    __table_args__ = (
        UniqueConstraint("employee_id", "fund_id", name="uq_employee_union_fund"),
    )

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(
        Integer,
        ForeignKey("employees.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    fund_id = Column(
        Integer, ForeignKey("union_funds.id", ondelete="CASCADE"), nullable=False
    )


class PayStubUnionStep(Base):
    """What processing a run did to an apprentice's hours toward the next
    step (the options piece), kept so a void puts it back."""

    __tablename__ = "pay_stub_union_steps"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    hours_before = Column(Numeric(10, 2), nullable=False, default=0)
    hours_credited = Column(Numeric(10, 2), nullable=False, default=0)
    hours_after = Column(Numeric(10, 2), nullable=False, default=0)
    from_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    to_classification_id = Column(
        Integer, ForeignKey("union_classifications.id"), nullable=True
    )
    # "Apprentice 1 to Apprentice 2", kept as the run said it
    from_name = Column(String(120), nullable=True)
    to_name = Column(String(120), nullable=True)
