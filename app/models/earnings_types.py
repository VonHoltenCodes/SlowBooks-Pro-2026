# ============================================================================
# Earnings types (#1690): the pay items a company sets up itself (holiday,
# sick, bereavement, jury duty, shift differential, commission) and the
# lines a pay stub was paid of them.
#
#   EarningsType     one item: how it is figured, which taxes apply to it,
#                    the expense account it posts to, whether its hours
#                    count toward overtime. Made inactive, never deleted,
#                    once a stub has used it.
#   PayStubEarning   a line of one type on one stub, frozen with the stub:
#                    the name, the figures, the tax switches and the account
#                    as they were when the stub was figured, so changing a
#                    type later changes no run already made.
# ============================================================================

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    false,
    func,
)
from sqlalchemy.orm import relationship

from app.database import Base

# How a line's amount is figured:
#   hours_rate         hours × the employee's rate
#   hours_multiplier   hours × the employee's rate × the type's multiplier
#   flat               the amount set on the type
#   typed              an amount typed on the pay run
CALC_METHODS = ("hours_rate", "hours_multiplier", "flat", "typed")
HOURS_METHODS = ("hours_rate", "hours_multiplier")


class EarningsType(Base):
    __tablename__ = "earnings_types"

    id = Column(Integer, primary_key=True, index=True)
    # as it prints on the pay stub
    name = Column(String(60), nullable=False)
    calc_method = Column(String(20), nullable=False, default="hours_rate")
    multiplier = Column(Numeric(8, 4), nullable=True)
    flat_amount = Column(Numeric(15, 2), nullable=True)

    # Which taxes the pay is subject to; every one unless switched off
    subject_federal = Column(Boolean, nullable=False, default=True)
    subject_state = Column(Boolean, nullable=False, default=True)
    subject_local = Column(Boolean, nullable=False, default=True)
    subject_ss = Column(Boolean, nullable=False, default=True)
    subject_medicare = Column(Boolean, nullable=False, default=True)
    subject_futa = Column(Boolean, nullable=False, default=True)
    subject_suta = Column(Boolean, nullable=False, default=True)

    # The hours are hours worked, to be weighed when a week passes 40
    counts_overtime = Column(Boolean, nullable=False, default=False)
    # NULL = the gross wages account the run posts to
    expense_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    # Prints the year's total in W-2 box 14 under this label; NULL = not there
    w2_box14_label = Column(String(20), nullable=True)
    # Not paid in cash (#1729): added to the wages of the taxes above and to
    # nothing else. Not in gross or net pay, and it posts nothing.
    non_cash = Column(Boolean, nullable=False, default=False, server_default=false())
    # Only for an employee marked as a more than 2% S corporation
    # shareholder (Employee.scorp_shareholder)
    shareholders_only = Column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    expense_account = relationship("Account")


# One name, whatever its case: two types that print alike could not be told
# apart on a stub or a report.
Index("uq_earnings_types_name_lower", func.lower(EarningsType.name), unique=True)


class PayStubEarning(Base):
    __tablename__ = "pay_stub_earnings"

    id = Column(Integer, primary_key=True, index=True)
    pay_stub_id = Column(
        Integer,
        ForeignKey("pay_stubs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    earnings_type_id = Column(
        Integer, ForeignKey("earnings_types.id"), nullable=False, index=True
    )
    name = Column(String(60), nullable=False)
    calc_method = Column(String(20), nullable=False)
    # Hours, the employee's rate and the multiplier for the types figured by
    # the hour; NULL on a flat or typed amount
    hours = Column(Numeric(10, 2), nullable=True)
    rate = Column(Numeric(12, 4), nullable=True)
    multiplier = Column(Numeric(8, 4), nullable=True)
    amount = Column(Numeric(15, 2), nullable=False, default=0)

    subject_federal = Column(Boolean, nullable=False, default=True)
    subject_state = Column(Boolean, nullable=False, default=True)
    subject_local = Column(Boolean, nullable=False, default=True)
    subject_ss = Column(Boolean, nullable=False, default=True)
    subject_medicare = Column(Boolean, nullable=False, default=True)
    subject_futa = Column(Boolean, nullable=False, default=True)
    subject_suta = Column(Boolean, nullable=False, default=True)

    counts_overtime = Column(Boolean, nullable=False, default=False)
    expense_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    w2_box14_label = Column(String(20), nullable=True)
    non_cash = Column(Boolean, nullable=False, default=False, server_default=false())
    sort_order = Column(Integer, nullable=False, default=0)

    pay_stub = relationship("PayStub", back_populates="earnings")
