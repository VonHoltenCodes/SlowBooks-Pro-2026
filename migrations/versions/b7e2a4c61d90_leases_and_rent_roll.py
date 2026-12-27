"""leases and the rent roll: a landlord's tenants, what each pays and for how
long

- leases — one per tenant agreement: the tenant (a customer, usually a
  sub-customer of the property), the unit, its square feet, the lease type
  (gross, modified gross, triple net), the term (no end date: month to
  month), the monthly base rent, the monthly recoveries billed on account
  (CAM, taxes, insurance), the security deposit held, the rent and
  recoveries items its bill uses, the recurring invoice that bills it once
  set up, the move-out date and notes.
- lease_rent_steps — a lease's scheduled rent changes: from a date, a
  monthly rent. One per lease per date.

Additive: two new tables, nothing else changes, so a company that keeps no
lease sees none of it. Each table is created only when it is missing, so
books built by create_all upgrade as a no-op. Downgrade drops both; the
recurring invoices set up from leases stay as ordinary recurring invoices.

Revision ID: b7e2a4c61d90
Revises: a1569c3e7d2b
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b7e2a4c61d90"
down_revision: Union[str, None] = "a1569c3e7d2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()
    if "leases" not in existing:
        _create_leases()
    if "lease_rent_steps" not in existing:
        _create_lease_rent_steps()


def _money(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(15, 2), nullable=False, server_default="0")


def _create_leases() -> None:
    op.create_table(
        "leases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=100), nullable=True),
        sa.Column("square_feet", sa.Numeric(12, 2), nullable=True),
        sa.Column(
            "lease_type",
            sa.String(length=20),
            nullable=False,
            server_default="gross",
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        _money("monthly_rent"),
        _money("monthly_recoveries"),
        _money("security_deposit"),
        sa.Column("rent_item_id", sa.Integer(), nullable=True),
        sa.Column("recoveries_item_id", sa.Integer(), nullable=True),
        sa.Column("recurring_invoice_id", sa.Integer(), nullable=True),
        sa.Column("move_out_date", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["rent_item_id"], ["items.id"]),
        sa.ForeignKeyConstraint(["recoveries_item_id"], ["items.id"]),
        sa.ForeignKeyConstraint(
            ["recurring_invoice_id"], ["recurring_invoices.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("recurring_invoice_id"),
    )
    op.create_index("ix_leases_id", "leases", ["id"], unique=False)
    op.create_index("ix_leases_customer_id", "leases", ["customer_id"], unique=False)


def _create_lease_rent_steps() -> None:
    op.create_table(
        "lease_rent_steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lease_id", sa.Integer(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("monthly_rent", sa.Numeric(15, 2), nullable=False),
        sa.ForeignKeyConstraint(["lease_id"], ["leases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "lease_id", "effective_date", name="uq_lease_rent_step_date"
        ),
    )
    op.create_index("ix_lease_rent_steps_id", "lease_rent_steps", ["id"], unique=False)
    op.create_index(
        "ix_lease_rent_steps_lease_id", "lease_rent_steps", ["lease_id"], unique=False
    )


def downgrade() -> None:
    # Dropping a table drops its indexes with it.
    existing = _tables()
    for table in ("lease_rent_steps", "leases"):
        if table in existing:
            op.drop_table(table)
