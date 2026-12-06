"""billing schedule: a customer's purchase order billed in milestones (#1090)

A job can be billed by a billing schedule: the customer's PO number and
value, and the milestones that value is invoiced in, each waiting on an
event marked complete by hand or on a date. Additive: two new tables,
nothing else changes, so a company that never makes a schedule sees none of
it.

- billing_schedules — one per job: the customer's PO number, date and value,
  and notes.
- billing_milestones — the schedule's rows: a description, a percent of the
  PO value or a fixed amount, the event and the date it waits on, the day
  the event was marked complete, whether its invoice line is taxable (off
  unless ticked), and the invoice that billed it.

Each table is created only when it is missing, so books built by create_all
upgrade as a no-op; a milestones table made before it had its taxable
column gets the column. downgrade drops both.

Revision ID: c1090b5d7f9a
Revises: c1231a7b9d2e
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1090b5d7f9a"
down_revision: Union[str, None] = "c1231a7b9d2e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()
    if "billing_schedules" not in existing:
        _create_billing_schedules()
    if "billing_milestones" not in existing:
        _create_billing_milestones()
    else:
        cols = {
            c["name"]
            for c in sa.inspect(op.get_bind()).get_columns("billing_milestones")
        }
        if "is_taxable" not in cols:
            with op.batch_alter_table("billing_milestones") as batch:
                batch.add_column(_is_taxable())


def _is_taxable() -> sa.Column:
    # off unless the milestone's Taxable box is ticked
    return sa.Column(
        "is_taxable", sa.Boolean(), nullable=False, server_default=sa.false()
    )


def _create_billing_schedules() -> None:
    op.create_table(
        "billing_schedules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("po_number", sa.String(length=100), nullable=True),
        sa.Column("po_date", sa.Date(), nullable=True),
        sa.Column(
            "total_amount", sa.Numeric(15, 2), nullable=False, server_default="0"
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_billing_schedules_id", "billing_schedules", ["id"], unique=False
    )
    op.create_index(
        "ix_billing_schedules_job_id", "billing_schedules", ["job_id"], unique=True
    )


def _create_billing_milestones() -> None:
    op.create_table(
        "billing_milestones",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("billing_schedule_id", sa.Integer(), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("description", sa.String(length=200), nullable=False),
        sa.Column("percent", sa.Numeric(7, 4), nullable=True),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column("event", sa.String(length=200), nullable=True),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("completed_on", sa.Date(), nullable=True),
        _is_taxable(),
        sa.Column("invoice_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["billing_schedule_id"], ["billing_schedules.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_billing_milestones_id", "billing_milestones", ["id"], unique=False
    )
    op.create_index(
        "ix_billing_milestones_billing_schedule_id",
        "billing_milestones",
        ["billing_schedule_id"],
        unique=False,
    )


def downgrade() -> None:
    # Dropping a table drops its indexes with it.
    existing = _tables()
    for table in ("billing_milestones", "billing_schedules"):
        if table in existing:
            op.drop_table(table)
