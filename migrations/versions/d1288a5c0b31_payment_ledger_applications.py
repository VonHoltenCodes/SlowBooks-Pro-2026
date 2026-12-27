"""A payment applied to a journal line on A/R or A/P (#1288)

A payment can settle a journal line that names its customer, and a bill
payment one that names its vendor, beside the invoices and bills it pays. Each
such part is a row of its own. Books that have none are as they were.

Revision ID: d1288a5c0b31
Revises: c1843e7a4b20
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1288a5c0b31"
down_revision: Union[str, None] = "c1843e7a4b20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table, the payment's column, the payments' table)
TABLES = (
    ("payment_ledger_applications", "payment_id", "payments"),
    ("bill_payment_ledger_applications", "bill_payment_id", "bill_payments"),
)


def upgrade() -> None:
    for table, payment_id, payments in TABLES:
        op.create_table(
            table,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column(payment_id, sa.Integer(), nullable=False),
            sa.Column("transaction_line_id", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                [payment_id], [f"{payments}.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["transaction_line_id"], ["transaction_lines.id"], ondelete="RESTRICT"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        for column in ("id", payment_id, "transaction_line_id"):
            op.create_index(op.f(f"ix_{table}_{column}"), table, [column])


def downgrade() -> None:
    for table, payment_id, _payments in reversed(TABLES):
        for column in ("transaction_line_id", payment_id, "id"):
            op.drop_index(op.f(f"ix_{table}_{column}"), table_name=table)
        op.drop_table(table)
