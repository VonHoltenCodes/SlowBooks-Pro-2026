# ============================================================================
# Budget vs Actual — budget amounts per account, by month or fiscal period
# Phase 10: Quick Wins + Medium Effort Features
# ============================================================================
#
# A row is one account's amount for one slot of a year, and the slot is
# either a calendar month or a fiscal period (#1504), never both:
#
# * ``month`` (1-12, ``period`` NULL): a monthly budget. ``year`` is the
#   calendar year and the month its calendar month, as every budget was
#   before #1504. A company on the Months fiscal calendar has only these.
# * ``period`` (1 to the year's period count, ``month`` NULL): a budget by
#   fiscal period on a period fiscal calendar (13 four-week periods, 4-4-5,
#   4-5-4, 5-4-4). ``year`` is the fiscal year's name ("FY2026" is 2026,
#   app.services.fiscal_calendar.year_label) and the period its number.
#
# Monthly budgets a company entered before it moved to a period calendar
# stay as they were entered: they are read as monthly budgets and never
# converted (app.routes.budgets says the rule). The API, not the database,
# checks that a row has exactly one of the two.

from sqlalchemy import (
    Column,
    Integer,
    Numeric,
    ForeignKey,
    DateTime,
    UniqueConstraint,
    func,
)

from app.database import Base


class Budget(Base):
    __tablename__ = "budgets"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    year = Column(Integer, nullable=False)
    # a monthly budget's calendar month, 1-12; NULL on a budget by period
    month = Column(Integer, nullable=True)
    # a budget by fiscal period's period number (#1504); NULL on a monthly one
    period = Column(Integer, nullable=True)
    amount = Column(Numeric(15, 2), default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "account_id", "year", "month", name="uq_budget_account_year_month"
        ),
        UniqueConstraint(
            "account_id", "year", "period", name="uq_budget_account_year_period"
        ),
    )
