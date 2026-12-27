"""Send an invoice through Stripe Invoicing (#1692)

What Stripe holds of an invoice sent that way, the credit memos made from its
refunds and credit notes, the customer's id at Stripe, and an item's Stripe
tax code and product. Every column is optional and the tables start empty: a
company that never turns this on has nothing in them.

Revision ID: d1692a5c3e70
Revises: d2340a6c51f7
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1692a5c3e70"
down_revision: Union[str, None] = "d2340a6c51f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "customers", sa.Column("stripe_customer_id", sa.String(100), nullable=True)
    )
    op.add_column(
        "customers", sa.Column("stripe_customer_livemode", sa.Boolean(), nullable=True)
    )
    op.add_column("items", sa.Column("stripe_tax_code", sa.String(20), nullable=True))
    op.add_column(
        "items", sa.Column("stripe_product_id", sa.String(100), nullable=True)
    )
    op.add_column(
        "invoices", sa.Column("stripe_invoice_number", sa.String(50), nullable=True)
    )
    op.create_table(
        "stripe_invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "invoice_id", sa.Integer(), sa.ForeignKey("invoices.id"), nullable=False
        ),
        sa.Column("send_key", sa.String(40), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("state", sa.String(20), nullable=False),
        sa.Column("livemode", sa.Boolean(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(), nullable=False),
        sa.Column("stripe_customer_id", sa.String(100), nullable=True),
        sa.Column("stripe_invoice_id", sa.String(100), nullable=True),
        sa.Column("stripe_number", sa.String(50), nullable=True),
        sa.Column("stripe_status", sa.String(20), nullable=True),
        sa.Column("hosted_url", sa.Text(), nullable=True),
        sa.Column("books_pretax", sa.Numeric(15, 2), nullable=True),
        sa.Column("stripe_pretax", sa.Numeric(15, 2), nullable=True),
        sa.Column("stripe_tax", sa.Numeric(15, 2), nullable=True),
        sa.Column("stripe_taxable", sa.Numeric(15, 2), nullable=True),
        sa.Column("stripe_total", sa.Numeric(15, 2), nullable=True),
        sa.Column("tax_parts", sa.Text(), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("notices", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
        sa.Column("paid_outside", sa.Numeric(15, 2), nullable=True),
        sa.Column("write_off_memo_id", sa.Integer(), nullable=True),
        sa.Column(
            "was_kept_off_online",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.UniqueConstraint("invoice_id", name="uq_stripe_invoices_invoice_id"),
        sa.UniqueConstraint("send_key", name="uq_stripe_invoices_send_key"),
        sa.UniqueConstraint(
            "stripe_invoice_id", name="uq_stripe_invoices_stripe_invoice_id"
        ),
    )
    op.create_table(
        "stripe_invoice_credits",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "stripe_invoice_row_id",
            sa.Integer(),
            sa.ForeignKey("stripe_invoices.id"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("taxable", sa.Numeric(15, 2), nullable=True),
        sa.Column("credit_memo_id", sa.Integer(), nullable=True),
        sa.Column("transaction_id", sa.Integer(), nullable=True),
        sa.UniqueConstraint(
            "external_id", name="uq_stripe_invoice_credits_external_id"
        ),
    )
    op.create_index(
        "ix_stripe_invoice_credits_stripe_invoice_row_id",
        "stripe_invoice_credits",
        ["stripe_invoice_row_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_stripe_invoice_credits_stripe_invoice_row_id",
        table_name="stripe_invoice_credits",
    )
    op.drop_table("stripe_invoice_credits")
    op.drop_table("stripe_invoices")
    op.drop_column("invoices", "stripe_invoice_number")
    op.drop_column("items", "stripe_product_id")
    op.drop_column("items", "stripe_tax_code")
    op.drop_column("customers", "stripe_customer_livemode")
    op.drop_column("customers", "stripe_customer_id")
