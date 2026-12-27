"""brokerage: agents, commission plans and deals (#1696)

- commission_plans, commission_plan_tiers, commission_plan_fees: how a
  commission is divided, as the brokerage enters it.
- brokerage_teams, brokerage_agents: a vendor's agent profile and team.
- agent_charges, agent_charges_taken: what an agent owes the brokerage and
  what closings took toward it.
- brokerage_deals, brokerage_deal_agents, brokerage_deal_referrals,
  brokerage_deal_bills: one side of a sale or lease on its own job, who is
  on it, and the bills its closing made.

Additive: new tables only, and nothing that exists is changed. Each table is
made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops them.

Revision ID: a6d3f08b1696
Revises: 1805a7e5c003
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a6d3f08b1696"
down_revision: Union[str, None] = "1805a7e5c003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# in the order their foreign keys need
TABLES = (
    "commission_plans",
    "commission_plan_tiers",
    "commission_plan_fees",
    "brokerage_teams",
    "brokerage_agents",
    "agent_charges",
    "brokerage_deals",
    "brokerage_deal_agents",
    "brokerage_deal_referrals",
    "brokerage_deal_bills",
    "agent_charges_taken",
)


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()
    if "commission_plans" not in existing:
        op.create_table(
            "commission_plans",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("agent_percent", sa.Numeric(7, 4), nullable=False),
            sa.Column("tier_method", sa.String(length=12), nullable=False),
            sa.Column("cap_amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("referral_timing", sa.String(length=14), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name", name="uq_commission_plan_name"),
        )
        op.create_index("ix_commission_plans_id", "commission_plans", ["id"])
    if "commission_plan_tiers" not in existing:
        op.create_table(
            "commission_plan_tiers",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("plan_id", sa.Integer(), nullable=False),
            sa.Column("threshold", sa.Numeric(15, 2), nullable=False),
            sa.Column("agent_percent", sa.Numeric(7, 4), nullable=False),
            sa.ForeignKeyConstraint(
                ["plan_id"], ["commission_plans.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("plan_id", "threshold", name="uq_commission_plan_tier"),
        )
        op.create_index("ix_commission_plan_tiers_id", "commission_plan_tiers", ["id"])
        op.create_index(
            "ix_commission_plan_tiers_plan_id", "commission_plan_tiers", ["plan_id"]
        )
    if "commission_plan_fees" not in existing:
        op.create_table(
            "commission_plan_fees",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("plan_id", sa.Integer(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("kind", sa.String(length=12), nullable=False),
            sa.Column("timing", sa.String(length=14), nullable=False),
            sa.Column("percent", sa.Numeric(7, 4), nullable=True),
            sa.Column("percent_of", sa.String(length=12), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("payee_vendor_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(
                ["plan_id"], ["commission_plans.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["payee_vendor_id"], ["vendors.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_commission_plan_fees_id", "commission_plan_fees", ["id"])
        op.create_index(
            "ix_commission_plan_fees_plan_id", "commission_plan_fees", ["plan_id"]
        )
    if "brokerage_teams" not in existing:
        op.create_table(
            "brokerage_teams",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name", name="uq_brokerage_team_name"),
        )
        op.create_index("ix_brokerage_teams_id", "brokerage_teams", ["id"])
    if "brokerage_agents" not in existing:
        op.create_table(
            "brokerage_agents",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("vendor_id", sa.Integer(), nullable=False),
            sa.Column("license_number", sa.String(length=100), nullable=True),
            sa.Column("license_expires", sa.Date(), nullable=True),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("plan_year_month", sa.Integer(), nullable=False),
            sa.Column("plan_year_day", sa.Integer(), nullable=False),
            sa.Column("team_id", sa.Integer(), nullable=True),
            sa.Column("leads_team", sa.Boolean(), nullable=False),
            sa.Column("plan_id", sa.Integer(), nullable=True),
            sa.Column("opening_date", sa.Date(), nullable=True),
            sa.Column("opening_commission", sa.Numeric(15, 2), nullable=False),
            sa.Column("opening_company_share", sa.Numeric(15, 2), nullable=False),
            sa.Column("customer_id", sa.Integer(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
            sa.ForeignKeyConstraint(["team_id"], ["brokerage_teams.id"]),
            sa.ForeignKeyConstraint(["plan_id"], ["commission_plans.id"]),
            sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_brokerage_agents_id", "brokerage_agents", ["id"])
        op.create_index(
            "ix_brokerage_agents_vendor_id",
            "brokerage_agents",
            ["vendor_id"],
            unique=True,
        )
        op.create_index("ix_brokerage_agents_team_id", "brokerage_agents", ["team_id"])
        op.create_index("ix_brokerage_agents_plan_id", "brokerage_agents", ["plan_id"])
    if "agent_charges" not in existing:
        op.create_table(
            "agent_charges",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("agent_id", sa.Integer(), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("description", sa.String(length=200), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("billed_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("invoice_id", sa.Integer(), nullable=True),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["agent_id"], ["brokerage_agents.id"]),
            sa.ForeignKeyConstraint(
                ["invoice_id"], ["invoices.id"], ondelete="SET NULL"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_agent_charges_id", "agent_charges", ["id"])
        op.create_index("ix_agent_charges_agent_id", "agent_charges", ["agent_id"])
        op.create_index("ix_agent_charges_invoice_id", "agent_charges", ["invoice_id"])
    if "brokerage_deals" not in existing:
        op.create_table(
            "brokerage_deals",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("job_id", sa.Integer(), nullable=False),
            sa.Column("deal_type", sa.String(length=8), nullable=False),
            sa.Column("side", sa.String(length=8), nullable=False),
            sa.Column("property_address", sa.String(length=200), nullable=False),
            sa.Column("property_city", sa.String(length=100), nullable=True),
            sa.Column("property_state", sa.String(length=2), nullable=True),
            sa.Column("property_zip", sa.String(length=20), nullable=True),
            sa.Column("price", sa.Numeric(15, 2), nullable=False),
            sa.Column("commission_percent", sa.Numeric(7, 4), nullable=True),
            sa.Column("commission_amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("contract_date", sa.Date(), nullable=True),
            sa.Column("expected_closing_date", sa.Date(), nullable=True),
            sa.Column("closed_date", sa.Date(), nullable=True),
            sa.Column("lead_source", sa.String(length=120), nullable=True),
            sa.Column("status", sa.String(length=12), nullable=False),
            sa.Column("closing_company", sa.String(length=200), nullable=True),
            sa.Column("closing_company_address", sa.Text(), nullable=True),
            sa.Column("closing_file_number", sa.String(length=60), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("close_seq", sa.Integer(), nullable=True),
            sa.Column("transaction_id", sa.Integer(), nullable=True),
            sa.Column("statement", sa.Text(), nullable=True),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
            sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_brokerage_deals_id", "brokerage_deals", ["id"])
        op.create_index(
            "ix_brokerage_deals_job_id", "brokerage_deals", ["job_id"], unique=True
        )
        op.create_index("ix_brokerage_deals_status", "brokerage_deals", ["status"])
    if "brokerage_deal_agents" not in existing:
        op.create_table(
            "brokerage_deal_agents",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("agent_id", sa.Integer(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("share_percent", sa.Numeric(7, 4), nullable=False),
            sa.Column("plan_id", sa.Integer(), nullable=True),
            sa.Column("paid_at_closing", sa.Boolean(), nullable=False),
            sa.Column("charges_limit", sa.Numeric(15, 2), nullable=True),
            sa.Column("split_commission", sa.Numeric(15, 2), nullable=True),
            sa.Column("split_company_share", sa.Numeric(15, 2), nullable=True),
            sa.Column("net_amount", sa.Numeric(15, 2), nullable=True),
            sa.ForeignKeyConstraint(
                ["deal_id"], ["brokerage_deals.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["agent_id"], ["brokerage_agents.id"]),
            sa.ForeignKeyConstraint(["plan_id"], ["commission_plans.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("deal_id", "agent_id", name="uq_brokerage_deal_agent"),
        )
        op.create_index("ix_brokerage_deal_agents_id", "brokerage_deal_agents", ["id"])
        op.create_index(
            "ix_brokerage_deal_agents_deal_id", "brokerage_deal_agents", ["deal_id"]
        )
        op.create_index(
            "ix_brokerage_deal_agents_agent_id", "brokerage_deal_agents", ["agent_id"]
        )
    if "brokerage_deal_referrals" not in existing:
        op.create_table(
            "brokerage_deal_referrals",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("vendor_id", sa.Integer(), nullable=False),
            sa.Column("percent", sa.Numeric(7, 4), nullable=True),
            sa.Column("amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("paid_at_closing", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(
                ["deal_id"], ["brokerage_deals.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_brokerage_deal_referrals_id", "brokerage_deal_referrals", ["id"]
        )
        op.create_index(
            "ix_brokerage_deal_referrals_deal_id",
            "brokerage_deal_referrals",
            ["deal_id"],
        )
        op.create_index(
            "ix_brokerage_deal_referrals_vendor_id",
            "brokerage_deal_referrals",
            ["vendor_id"],
        )
    if "brokerage_deal_bills" not in existing:
        op.create_table(
            "brokerage_deal_bills",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("bill_id", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["deal_id"], ["brokerage_deals.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["bill_id"], ["bills.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_brokerage_deal_bills_id", "brokerage_deal_bills", ["id"])
        op.create_index(
            "ix_brokerage_deal_bills_deal_id", "brokerage_deal_bills", ["deal_id"]
        )
        op.create_index(
            "ix_brokerage_deal_bills_bill_id",
            "brokerage_deal_bills",
            ["bill_id"],
            unique=True,
        )
    if "agent_charges_taken" not in existing:
        op.create_table(
            "agent_charges_taken",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("charge_id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.ForeignKeyConstraint(
                ["charge_id"], ["agent_charges.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["deal_id"], ["brokerage_deals.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_agent_charges_taken_id", "agent_charges_taken", ["id"])
        op.create_index(
            "ix_agent_charges_taken_charge_id", "agent_charges_taken", ["charge_id"]
        )
        op.create_index(
            "ix_agent_charges_taken_deal_id", "agent_charges_taken", ["deal_id"]
        )


def downgrade() -> None:
    existing = _tables()
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
