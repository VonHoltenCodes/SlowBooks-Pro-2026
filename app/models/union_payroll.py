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
# Pay runs (piece 2) and fund reports (piece 3) read these; nothing here
# posts or computes pay.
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
    sort_order = Column(Integer, nullable=False, default=100)
    is_active = Column(Boolean, nullable=False, default=True)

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
