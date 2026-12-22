# ============================================================================
# Brokerage (#1696): a real estate company's deals, its agents, their
# commission plans and what a closing posts.
#
#   CommissionPlan      how a commission is divided, as the brokerage enters
#                       it: the agent's percent, tiers by the commission
#                       brought in during the agent's plan year, a cap on the
#                       company's share, and when a referral fee comes out.
#   CommissionPlanTier  from this much in the plan year, this percent.
#   CommissionPlanFee   a fee, franchise fee or team split the plan takes on
#                       every deal, before or after the split.
#   BrokerageTeam       agents who work together; one of them leads it.
#   BrokerageAgent      a vendor's agent profile. The vendor is who bills,
#                       Pay Bills and the 1099 name, as for any vendor.
#   AgentCharge         what an agent owes the brokerage (a desk fee, dues).
#   AgentChargeTaken    what a closing took out of a commission toward one.
#   BrokerageDeal       one side of a sale or a lease, on a job of its own.
#   DealAgent           an agent on it, their percent of the side's
#                       commission, and, once closed, what the closing
#                       figured: the plan year's totals are read from these.
#   DealReferral        a fee owed to another brokerage on this deal.
#   DealBill            the bills a closing made, void ones included.
#   TrustAccount        a bank account marked as holding other people's money.
#   TrustEntry          one receipt or payment on a deal's trust ledger, void
#                       ones included.
#   TrustOwnEntry       the brokerage's own money in a trust account, kept there
#                       for the bank's service charges, and those charges.
#   TrustStatement      a trust account's bank statement: the day it was
#                       received, and the day it was reconciled.
#   EarnestHeld         earnest money someone else holds: a record, no posting.
#
# See app/services/brokerage.py for the arithmetic, brokerage_closing.py for
# what a closing posts and trust.py for the money held for others.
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
from sqlalchemy.orm import relationship

from app.database import Base

SIDES = ("listing", "buyer", "both")
DEAL_TYPES = ("sale", "lease")
DEAL_STATUSES = ("pending", "closed", "fell_through")
# What a tier's threshold does to the deal that reaches it: the part past it
# takes the new percent, or the whole deal keeps the percent it started at.
TIER_METHODS = ("split_deal", "next_deal")
# Where a fee comes out: of the commission before it is split, of the
# agent's share after, or of the company's share after.
TIMINGS = ("before_split", "agent_share", "company_share")
FEE_KINDS = ("fee", "franchise", "team")
# What a fee's percent is a percent of: the agent's part of the commission,
# or what is left of the amount it comes out of.
PERCENT_OF = ("commission", "remaining")
# Money on a deal's trust ledger: taken in, or paid out to someone. The
# commission is the brokerage's own, moved to its operating account.
TRUST_KINDS = ("receipt", "closing", "refund", "default", "other", "commission")
# Who holds earnest money the brokerage does not, and why it was released
HOLDER_KINDS = (
    "title_company",
    "closing_company",
    "attorney",
    "other_brokerage",
    "other",
)
RELEASE_REASONS = ("closing", "fell_through")
# The brokerage's own money in a trust account: put in, taken by the bank as
# a service charge, or taken back out
OWN_KINDS = ("in", "fee", "out")
# How a receipt was paid, and what the time to deposit it runs from: the
# accepted contract (a lease agreed to), or receipt of the money
PAID_BY = ("check", "cash", "electronic", "other")
DEPOSIT_CLOCKS = ("contract", "receipt")
# What money is paid out under, besides the closing or the deal's end
DIRECTION_KINDS = ("written", "contract", "court")
# How a dispute over the money ended
DISPUTE_OUTCOMES = ("release", "court", "state")


class CommissionPlan(Base):
    __tablename__ = "commission_plans"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    # The agent's percent of the commission: 70 is 70%
    agent_percent = Column(Numeric(7, 4), nullable=False)
    tier_method = Column(String(12), nullable=False, default="split_deal")
    # The most the company's split keeps in a plan year. Blank: no cap.
    cap_amount = Column(Numeric(15, 2), nullable=True)
    referral_timing = Column(String(14), nullable=False, default="before_split")
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (UniqueConstraint("name", name="uq_commission_plan_name"),)

    tiers = relationship(
        "CommissionPlanTier",
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="CommissionPlanTier.threshold",
    )
    fees = relationship(
        "CommissionPlanFee",
        back_populates="plan",
        cascade="all, delete-orphan",
        order_by="CommissionPlanFee.sort_order",
    )


class CommissionPlanTier(Base):
    __tablename__ = "commission_plan_tiers"

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(
        Integer,
        ForeignKey("commission_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Commission brought in during the plan year, at or past which the
    # percent applies
    threshold = Column(Numeric(15, 2), nullable=False)
    agent_percent = Column(Numeric(7, 4), nullable=False)

    __table_args__ = (
        UniqueConstraint("plan_id", "threshold", name="uq_commission_plan_tier"),
    )

    plan = relationship("CommissionPlan", back_populates="tiers")


class CommissionPlanFee(Base):
    __tablename__ = "commission_plan_fees"

    id = Column(Integer, primary_key=True, index=True)
    plan_id = Column(
        Integer,
        ForeignKey("commission_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sort_order = Column(Integer, nullable=False, default=0)
    name = Column(String(120), nullable=False)
    kind = Column(String(12), nullable=False, default="fee")
    timing = Column(String(14), nullable=False, default="before_split")
    # A percent or an amount, never both
    percent = Column(Numeric(7, 4), nullable=True)
    percent_of = Column(String(12), nullable=False, default="commission")
    amount = Column(Numeric(15, 2), nullable=True)
    # Who it is paid to: a franchise fee's franchisor. Blank on a fee: the
    # company keeps it. A team split is paid to the team's lead.
    payee_vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)

    plan = relationship("CommissionPlan", back_populates="fees")
    payee = relationship("Vendor", foreign_keys=[payee_vendor_id])


class BrokerageTeam(Base):
    __tablename__ = "brokerage_teams"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint("name", name="uq_brokerage_team_name"),)

    agents = relationship("BrokerageAgent", back_populates="team")

    @property
    def lead(self):
        return next((a for a in self.agents if a.leads_team), None)


class BrokerageAgent(Base):
    __tablename__ = "brokerage_agents"

    id = Column(Integer, primary_key=True, index=True)
    vendor_id = Column(
        Integer, ForeignKey("vendors.id"), nullable=False, unique=True, index=True
    )
    license_number = Column(String(100), nullable=True)
    license_expires = Column(Date, nullable=True)
    start_date = Column(Date, nullable=True)
    # The day the plan year starts, every year: 1 and 1 is January 1
    plan_year_month = Column(Integer, nullable=False, default=1)
    plan_year_day = Column(Integer, nullable=False, default=1)
    team_id = Column(
        Integer, ForeignKey("brokerage_teams.id"), nullable=True, index=True
    )
    leads_team = Column(Boolean, nullable=False, default=False)
    plan_id = Column(
        Integer, ForeignKey("commission_plans.id"), nullable=True, index=True
    )
    # What the agent had already brought in, and the company's share of it,
    # in the plan year this date falls in, before SlowBooks Pro kept deals
    opening_date = Column(Date, nullable=True)
    opening_commission = Column(Numeric(15, 2), nullable=False, default=0)
    opening_company_share = Column(Numeric(15, 2), nullable=False, default=0)
    # Who a billed charge is invoiced to: a customer for the same person
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=True)
    # The office the agent works from, as the brokerage calls it
    office = Column(String(120), nullable=True)
    notes = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    vendor = relationship("Vendor", foreign_keys=[vendor_id])
    customer = relationship("Customer", foreign_keys=[customer_id])
    team = relationship("BrokerageTeam", back_populates="agents")
    plan = relationship("CommissionPlan")
    charges = relationship(
        "AgentCharge", back_populates="agent", order_by="AgentCharge.date"
    )

    @property
    def name(self) -> str:
        return self.vendor.name if self.vendor else ""


class AgentCharge(Base):
    __tablename__ = "agent_charges"

    id = Column(Integer, primary_key=True, index=True)
    agent_id = Column(
        Integer, ForeignKey("brokerage_agents.id"), nullable=False, index=True
    )
    date = Column(Date, nullable=False)
    description = Column(String(200), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    # What of it was billed, and the invoice that billed it. A void invoice
    # counts as none.
    billed_amount = Column(Numeric(15, 2), nullable=False, default=0)
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    agent = relationship("BrokerageAgent", back_populates="charges")
    invoice = relationship("Invoice")
    taken = relationship(
        "AgentChargeTaken", back_populates="charge", cascade="all, delete-orphan"
    )


class BrokerageDeal(Base):
    __tablename__ = "brokerage_deals"

    id = Column(Integer, primary_key=True, index=True)
    # The deal's own job: its income, cost and profit, and its client
    job_id = Column(
        Integer, ForeignKey("jobs.id"), nullable=False, unique=True, index=True
    )
    deal_type = Column(String(8), nullable=False, default="sale")
    side = Column(String(8), nullable=False)
    property_address = Column(String(200), nullable=False)
    property_city = Column(String(100), nullable=True)
    property_state = Column(String(2), nullable=True)
    property_zip = Column(String(20), nullable=True)
    # The sale price, or a lease's total rent
    price = Column(Numeric(15, 2), nullable=False, default=0)
    # The side's commission: a percent of the price, or an amount
    commission_percent = Column(Numeric(7, 4), nullable=True)
    commission_amount = Column(Numeric(15, 2), nullable=True)
    contract_date = Column(Date, nullable=True)
    expected_closing_date = Column(Date, nullable=True)
    closed_date = Column(Date, nullable=True)
    lead_source = Column(String(120), nullable=True)
    # The office the deal counts for; a new deal takes its first agent's
    office = Column(String(120), nullable=True)
    # The part of the brokerage's commission it is to take out of the money it
    # holds for this deal, not from the closing company
    commission_from_trust = Column(Numeric(15, 2), nullable=True)
    status = Column(String(12), nullable=False, default="pending", index=True)
    closing_company = Column(String(200), nullable=True)
    closing_company_address = Column(Text, nullable=True)
    closing_file_number = Column(String(60), nullable=True)
    notes = Column(Text, nullable=True)
    # What a state's trust account rule asks for (services/trust_rules); none
    # of it posts. The parties: the seller or landlord, the buyer or tenant
    seller_names = Column(String(400), nullable=True)
    buyer_names = Column(String(400), nullable=True)
    # The day the brokerage had notice that the deal closed or ended
    notice_date = Column(Date, nullable=True)
    # What the money is paid out under, its date and who gave it
    direction_kind = Column(String(10), nullable=True)
    direction_date = Column(Date, nullable=True)
    direction_note = Column(String(400), nullable=True)
    # A dispute over the money, and how it ended
    disputed_date = Column(Date, nullable=True)
    dispute_note = Column(String(500), nullable=True)
    dispute_outcome = Column(String(10), nullable=True)
    dispute_outcome_date = Column(Date, nullable=True)
    # The order deals closed on one day were closed in; kept by a reopened
    # deal, so correcting it does not move it behind the others
    close_seq = Column(Integer, nullable=True)
    # The closing's own entry, and the statement as it was posted (JSON)
    transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    statement = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    job = relationship("Job")
    agents = relationship(
        "DealAgent",
        back_populates="deal",
        cascade="all, delete-orphan",
        order_by="DealAgent.sort_order",
    )
    referrals = relationship(
        "DealReferral",
        back_populates="deal",
        cascade="all, delete-orphan",
        order_by="DealReferral.sort_order",
    )
    bills = relationship(
        "DealBill",
        back_populates="deal",
        cascade="all, delete-orphan",
        order_by="DealBill.id",
    )
    trust_entries = relationship(
        "TrustEntry", back_populates="deal", order_by="TrustEntry.id"
    )
    earnest_held = relationship(
        "EarnestHeld",
        back_populates="deal",
        cascade="all, delete-orphan",
        order_by="EarnestHeld.id",
    )


class DealAgent(Base):
    __tablename__ = "brokerage_deal_agents"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(
        Integer,
        ForeignKey("brokerage_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    agent_id = Column(
        Integer, ForeignKey("brokerage_agents.id"), nullable=False, index=True
    )
    sort_order = Column(Integer, nullable=False, default=0)
    # Of the side's commission; a deal's agents add up to 100
    share_percent = Column(Numeric(7, 4), nullable=False)
    # Blank: the agent's own plan
    plan_id = Column(Integer, ForeignKey("commission_plans.id"), nullable=True)
    # The closing company pays the agent, so the brokerage never holds it
    paid_at_closing = Column(Boolean, nullable=False, default=False)
    # The most this deal takes toward what the agent owes. Blank: all of it.
    charges_limit = Column(Numeric(15, 2), nullable=True)
    # Set while the deal is closed: the commission that was split and the
    # company's share of it, which the plan year's totals are added up from
    split_commission = Column(Numeric(15, 2), nullable=True)
    split_company_share = Column(Numeric(15, 2), nullable=True)
    net_amount = Column(Numeric(15, 2), nullable=True)

    __table_args__ = (
        UniqueConstraint("deal_id", "agent_id", name="uq_brokerage_deal_agent"),
    )

    deal = relationship("BrokerageDeal", back_populates="agents")
    agent = relationship("BrokerageAgent")
    plan = relationship("CommissionPlan")


class DealReferral(Base):
    __tablename__ = "brokerage_deal_referrals"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(
        Integer,
        ForeignKey("brokerage_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sort_order = Column(Integer, nullable=False, default=0)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=False, index=True)
    # Of the side's commission, or an amount
    percent = Column(Numeric(7, 4), nullable=True)
    amount = Column(Numeric(15, 2), nullable=True)
    paid_at_closing = Column(Boolean, nullable=False, default=False)

    deal = relationship("BrokerageDeal", back_populates="referrals")
    vendor = relationship("Vendor")


class DealBill(Base):
    __tablename__ = "brokerage_deal_bills"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(
        Integer,
        ForeignKey("brokerage_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    bill_id = Column(
        Integer, ForeignKey("bills.id"), nullable=False, unique=True, index=True
    )

    deal = relationship("BrokerageDeal", back_populates="bills")
    bill = relationship("Bill")


class AgentChargeTaken(Base):
    __tablename__ = "agent_charges_taken"

    id = Column(Integer, primary_key=True, index=True)
    charge_id = Column(
        Integer,
        ForeignKey("agent_charges.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    deal_id = Column(
        Integer,
        ForeignKey("brokerage_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    amount = Column(Numeric(15, 2), nullable=False)

    charge = relationship("AgentCharge", back_populates="taken")
    deal = relationship("BrokerageDeal")


class TrustAccount(Base):
    """A bank account marked as a trust account: it holds money that belongs
    to others, and only a deal's own receipts and payments post to it."""

    __tablename__ = "trust_accounts"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(
        Integer, ForeignKey("accounts.id"), nullable=False, unique=True, index=True
    )
    # The newest ledger entry there was when it was marked: anything on the
    # account up to it belongs to the time before. A plain id, no foreign key.
    last_transaction_id = Column(Integer, nullable=False, default=0)
    # The bank's address; its name and the account number, encrypted, are the
    # account's check details (models/bank_check_details.py)
    bank_address = Column(Text, nullable=True)
    # The least the bank asks to be kept there to charge nothing, and where
    # the proof of that is
    own_minimum = Column(Numeric(15, 2), nullable=True)
    own_minimum_proof = Column(String(300), nullable=True)
    # The one deal it was opened for. A plain id, no foreign key.
    deal_id = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    account = relationship("Account")


class TrustEntry(Base):
    __tablename__ = "trust_entries"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(
        Integer, ForeignKey("brokerage_deals.id"), nullable=False, index=True
    )
    # The trust account the money went into or came out of
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    kind = Column(String(12), nullable=False)
    date = Column(Date, nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    # Who it came from or went to; blank for the brokerage's own commission
    party = Column(String(200), nullable=True)
    reference = Column(String(60), nullable=True)
    memo = Column(String(500), nullable=True)
    # The operating account a commission was moved to
    to_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=False, index=True
    )
    void_transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    voided = Column(Boolean, nullable=False, default=False)
    # A receipt's own facts, which change no posting: the day it was put in
    # the bank, what that is timed from, how it was paid, who it was paid
    # for when not the payer, and the day the payor was given a receipt
    deposited_date = Column(Date, nullable=True)
    deposit_clock = Column(String(10), nullable=True)
    paid_by = Column(String(12), nullable=True)
    on_behalf_of = Column(String(200), nullable=True)
    receipt_given_date = Column(Date, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    deal = relationship("BrokerageDeal", back_populates="trust_entries")
    account = relationship("Account", foreign_keys=[account_id])
    to_account = relationship("Account", foreign_keys=[to_account_id])


class TrustOwnEntry(Base):
    """The brokerage's own money in a trust account. It is on no deal."""

    __tablename__ = "trust_own_entries"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    kind = Column(String(4), nullable=False)
    date = Column(Date, nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    # The bank account it came from or went to, or the expense account a
    # service charge is posted to
    other_account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False)
    reference = Column(String(60), nullable=True)
    memo = Column(String(500), nullable=True)
    transaction_id = Column(
        Integer, ForeignKey("transactions.id"), nullable=False, index=True
    )
    void_transaction_id = Column(Integer, ForeignKey("transactions.id"), nullable=True)
    voided = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    account = relationship("Account", foreign_keys=[account_id])
    other_account = relationship("Account", foreign_keys=[other_account_id])


class TrustStatement(Base):
    __tablename__ = "trust_statements"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id"), nullable=False, index=True)
    # The day the statement ends, and the day it was received
    statement_date = Column(Date, nullable=False)
    received_date = Column(Date, nullable=False)
    # Blank: the day its bank reconciliation was completed here
    reconciled_date = Column(Date, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        UniqueConstraint("account_id", "statement_date", name="uq_trust_statement"),
    )


class EarnestHeld(Base):
    __tablename__ = "brokerage_earnest_held"

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(
        Integer,
        ForeignKey("brokerage_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    holder_kind = Column(String(16), nullable=False)
    holder_name = Column(String(200), nullable=False)
    amount = Column(Numeric(15, 2), nullable=False)
    delivered_date = Column(Date, nullable=True)
    # Its release: when, why (the closing, or the deal fell through), to whom
    released_date = Column(Date, nullable=True)
    release_reason = Column(String(12), nullable=True)
    released_to = Column(String(200), nullable=True)
    notes = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    deal = relationship("BrokerageDeal", back_populates="earnest_held")


# Money held for others: added after the tables below, in its own migration
TRUST_TABLES = (TrustAccount, TrustEntry, EarnestHeld)
# A state's rule, and the brokerage's own money: the migration after that
RULE_TABLES = (TrustOwnEntry, TrustStatement)

TABLES = (
    CommissionPlan,
    CommissionPlanTier,
    CommissionPlanFee,
    BrokerageTeam,
    BrokerageAgent,
    AgentCharge,
    BrokerageDeal,
    DealAgent,
    DealReferral,
    DealBill,
    AgentChargeTaken,
)
