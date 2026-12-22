"""brokerage: earnest money, trust accounts and offices (#1696)

- trust_accounts: the bank accounts marked as holding other people's money.
- trust_entries: each deal's trust ledger, every receipt and payment.
- brokerage_earnest_held: earnest money someone else holds; posts nothing.
- brokerage_agents.office, brokerage_deals.office: for commission by office.
- brokerage_deals.commission_from_trust: the part of the commission the
  brokerage takes out of what it holds for the deal.

Additive: three tables and three nullable columns, each made only when
missing (books built by create_all upgrade as a no-op). No account is marked
as a trust account by this step. Downgrade drops them.

Revision ID: b8e41c7d1696
Revises: a6d3f08b1696
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b8e41c7d1696"
down_revision: Union[str, None] = "a6d3f08b1696"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# in the order their foreign keys need
TABLES = ("trust_accounts", "trust_entries", "brokerage_earnest_held")
COLUMNS = (
    ("brokerage_agents", "office", sa.String(length=120)),
    ("brokerage_deals", "office", sa.String(length=120)),
    ("brokerage_deals", "commission_from_trust", sa.Numeric(15, 2)),
)


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    for table, name, kind in COLUMNS:
        if name not in _columns(table):
            op.add_column(table, sa.Column(name, kind, nullable=True))
    existing = _tables()
    if "trust_accounts" not in existing:
        op.create_table(
            "trust_accounts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("last_transaction_id", sa.Integer(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_trust_accounts_id", "trust_accounts", ["id"])
        op.create_index(
            "ix_trust_accounts_account_id",
            "trust_accounts",
            ["account_id"],
            unique=True,
        )
    if "trust_entries" not in existing:
        op.create_table(
            "trust_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=12), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("party", sa.String(length=200), nullable=True),
            sa.Column("reference", sa.String(length=60), nullable=True),
            sa.Column("memo", sa.String(length=500), nullable=True),
            sa.Column("to_account_id", sa.Integer(), nullable=True),
            sa.Column("transaction_id", sa.Integer(), nullable=False),
            sa.Column("void_transaction_id", sa.Integer(), nullable=True),
            sa.Column("voided", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["deal_id"], ["brokerage_deals.id"]),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["to_account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"]),
            sa.ForeignKeyConstraint(["void_transaction_id"], ["transactions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        for column in ("id", "deal_id", "account_id", "transaction_id"):
            op.create_index(f"ix_trust_entries_{column}", "trust_entries", [column])
    if "brokerage_earnest_held" not in existing:
        op.create_table(
            "brokerage_earnest_held",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("deal_id", sa.Integer(), nullable=False),
            sa.Column("holder_kind", sa.String(length=16), nullable=False),
            sa.Column("holder_name", sa.String(length=200), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("delivered_date", sa.Date(), nullable=True),
            sa.Column("released_date", sa.Date(), nullable=True),
            sa.Column("release_reason", sa.String(length=12), nullable=True),
            sa.Column("released_to", sa.String(length=200), nullable=True),
            sa.Column("notes", sa.String(length=500), nullable=True),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(
                ["deal_id"], ["brokerage_deals.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        for column in ("id", "deal_id"):
            op.create_index(
                f"ix_brokerage_earnest_held_{column}",
                "brokerage_earnest_held",
                [column],
            )


def downgrade() -> None:
    existing = _tables()
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
    for table, name, _kind in reversed(COLUMNS):
        if name in _columns(table):
            op.drop_column(table, name)
