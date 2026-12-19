# ============================================================================
# Bank Rules — auto-categorize imported transactions by payee pattern
# Phase 10: Quick Wins + Medium Effort Features
# ============================================================================

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    func,
)

from app.database import Base


class BankRule(Base):
    __tablename__ = "bank_rules"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    pattern = Column(String(200), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    # the class and job a matched line comes in with (#675); NULL = none
    class_id = Column(Integer, ForeignKey("classes.id"), nullable=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=True)
    # where on that job a matched line's cost belongs (#1501): the cost code
    # and cost type it is added with, only with the rule's job; NULL = none
    # (a blank type is the code's own)
    cost_code_id = Column(Integer, ForeignKey("cost_codes.id"), nullable=True)
    cost_type = Column(String(20), nullable=True)
    # the customer a matched money-in line is added for, beside the vendor
    # for money out, and the memo it posts with (#1075); NULL = none
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    memo = Column(String(500), nullable=True)
    # the amount a matched line has: the smallest and the largest, compared
    # without the sign to the cent (the same figure in both is that amount
    # exactly), and its direction, "in" or "out"; NULL = any (#1351)
    amount_min = Column(Numeric(15, 2), nullable=True)
    amount_max = Column(Numeric(15, 2), nullable=True)
    amount_direction = Column(String(3), nullable=True)
    rule_type = Column(String(20), default="contains")  # contains, starts_with, exact
    # a second pattern, on the description (the text the bank prints beside
    # the payee: a meter number, a service address), and how it joins the
    # payee pattern: "none" (the payee alone, every rule before these
    # columns), "and" or "or" (bank_rules_engine.DESCRIPTION_JOINS)
    description_pattern = Column(String(200), nullable=True)
    description_rule_type = Column(String(20), nullable=True)
    description_join = Column(
        String(10), nullable=False, default="none", server_default="none"
    )
    priority = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
