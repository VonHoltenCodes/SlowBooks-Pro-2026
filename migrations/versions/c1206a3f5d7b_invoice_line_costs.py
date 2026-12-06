"""bill job costs: the costs an invoice line bills (#1206)

A bill line or an expense line marked billable to a job could not be put
on the customer's invoice, and nothing recorded that it had been billed.
``invoice_line_costs`` is that record: one row per cost, or part of a cost,
billed on an invoice line, with the amount at cost and the markup it was
billed at. What a cost has left to bill is its amount less its rows, so a
cost can be billed in parts. A row is never a posting.

The ``billed_invoice_line_id`` columns reserved on bill_lines and
transaction_lines (f0a1b2c3d4e5) were never written and stay as they are.

Idempotent (a database built by create_all already has the table).

Revision ID: c1206a3f5d7b
Revises: c1090b5d7f9a
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1206a3f5d7b"
down_revision: Union[str, None] = "c1090b5d7f9a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "invoice_line_costs"
INDEXED = ("id", "invoice_id", "invoice_line_id", "bill_line_id", "transaction_line_id")


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE in insp.get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("invoice_id", sa.Integer(), nullable=False),
        sa.Column("invoice_line_id", sa.Integer(), nullable=False),
        sa.Column("bill_line_id", sa.Integer(), nullable=True),
        sa.Column("transaction_line_id", sa.Integer(), nullable=True),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("markup_pct", sa.Numeric(7, 4), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name="fk_invoice_line_costs_invoice_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_line_id"],
            ["invoice_lines.id"],
            name="fk_invoice_line_costs_invoice_line_id",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["bill_line_id"],
            ["bill_lines.id"],
            name="fk_invoice_line_costs_bill_line_id",
        ),
        sa.ForeignKeyConstraint(
            ["transaction_line_id"],
            ["transaction_lines.id"],
            name="fk_invoice_line_costs_transaction_line_id",
        ),
        sa.CheckConstraint(
            "(bill_line_id IS NOT NULL AND transaction_line_id IS NULL) OR "
            "(bill_line_id IS NULL AND transaction_line_id IS NOT NULL)",
            name="ck_invoice_line_costs_one_source",
        ),
        sa.CheckConstraint("amount > 0", name="ck_invoice_line_costs_amount"),
    )
    for column in INDEXED:
        op.create_index(f"ix_{TABLE}_{column}", TABLE, [column])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    for column in INDEXED:
        op.drop_index(f"ix_{TABLE}_{column}", table_name=TABLE)
    op.drop_table(TABLE)
