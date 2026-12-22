"""brokerage: a state's trust account rule, and the brokerage's own funds (#1696)

- trust_own_entries: the brokerage's own money in a trust account, kept for
  the bank's service charges, and those charges.
- trust_statements: the day a trust account's bank statement was received and
  the day it was reconciled.
- brokerage_deals, trust_entries, trust_accounts: what a state's rule asks to
  have on file (the parties, notice, directions, disputes, when a receipt was
  deposited, the bank's address and its minimum). None of it posts.

Additive: two tables and nullable columns, each made only when missing (books
built by create_all upgrade as a no-op). Downgrade drops them.

Revision ID: c2f95a3e1696
Revises: b8e41c7d1696
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2f95a3e1696"
down_revision: Union[str, None] = "b8e41c7d1696"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("trust_own_entries", "trust_statements")
COLUMNS = (
    ("brokerage_deals", "seller_names", sa.String(length=400)),
    ("brokerage_deals", "buyer_names", sa.String(length=400)),
    ("brokerage_deals", "notice_date", sa.Date()),
    ("brokerage_deals", "direction_kind", sa.String(length=10)),
    ("brokerage_deals", "direction_date", sa.Date()),
    ("brokerage_deals", "direction_note", sa.String(length=400)),
    ("brokerage_deals", "disputed_date", sa.Date()),
    ("brokerage_deals", "dispute_note", sa.String(length=500)),
    ("brokerage_deals", "dispute_outcome", sa.String(length=10)),
    ("brokerage_deals", "dispute_outcome_date", sa.Date()),
    ("trust_entries", "deposited_date", sa.Date()),
    ("trust_entries", "deposit_clock", sa.String(length=10)),
    ("trust_entries", "paid_by", sa.String(length=12)),
    ("trust_entries", "on_behalf_of", sa.String(length=200)),
    ("trust_entries", "receipt_given_date", sa.Date()),
    ("trust_accounts", "bank_address", sa.Text()),
    ("trust_accounts", "own_minimum", sa.Numeric(15, 2)),
    ("trust_accounts", "own_minimum_proof", sa.String(length=300)),
    ("trust_accounts", "deal_id", sa.Integer()),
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
    if "trust_own_entries" not in existing:
        op.create_table(
            "trust_own_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=4), nullable=False),
            sa.Column("date", sa.Date(), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("other_account_id", sa.Integer(), nullable=False),
            sa.Column("reference", sa.String(length=60), nullable=True),
            sa.Column("memo", sa.String(length=500), nullable=True),
            sa.Column("transaction_id", sa.Integer(), nullable=False),
            sa.Column("void_transaction_id", sa.Integer(), nullable=True),
            sa.Column("voided", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["other_account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"]),
            sa.ForeignKeyConstraint(["void_transaction_id"], ["transactions.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        for column in ("id", "account_id", "transaction_id"):
            op.create_index(
                f"ix_trust_own_entries_{column}", "trust_own_entries", [column]
            )
    if "trust_statements" not in existing:
        op.create_table(
            "trust_statements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("statement_date", sa.Date(), nullable=False),
            sa.Column("received_date", sa.Date(), nullable=False),
            sa.Column("reconciled_date", sa.Date(), nullable=True),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "account_id", "statement_date", name="uq_trust_statement"
            ),
        )
        for column in ("id", "account_id"):
            op.create_index(
                f"ix_trust_statements_{column}", "trust_statements", [column]
            )


def downgrade() -> None:
    existing = _tables()
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
    for table, name, _kind in reversed(COLUMNS):
        if name in _columns(table):
            op.drop_column(table, name)
