"""lien waivers received, lien notices received, and payment holds SlowBooks
Pro places from the paperwork (#1569)

- incoming_lien_waivers — a waiver a sub or supplier gave the contractor:
  the vendor, the job, the bill and the purchase order it names, the kind
  (conditional or unconditional, progress or final), the through date, the
  amount, the day it came in, who signed it, notes. The signed paper is an
  attachment (entity type "incoming_lien_waiver").
- lien_notices — a notice the contractor received (a preliminary notice, a
  notice of intent to lien, a lien claim): the job, who sent it, the dates
  typed from the paper, the amount it names, notes. No date is worked out.
- bills.hold_placed_by and bills.hold_facts — "program" and the facts when
  SlowBooks Pro placed a bill's hold; NULL for a person's hold and for every
  bill already in the books, so no existing hold changes.
- bill_hold_releases — the facts a person let go on a bill when releasing
  its hold, so the same fact does not hold the bill again.

Additive: a company that records no waiver and leaves the setting off sees
nothing new happen. Each table and column is made only when missing (books
built by create_all upgrade as a no-op). Downgrade drops them; holds already
placed stay on their bills as ordinary holds.

Revision ID: a1569c3e7d2b
Revises: f3c8a2d6b190
Create Date: 2026-12-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a1569c3e7d2b"
down_revision: Union[str, None] = "f3c8a2d6b190"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BILL_COLUMNS = ("hold_placed_by", "hold_facts")


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _bill_columns() -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns("bills")}


def upgrade() -> None:
    existing = _tables()
    if "bills" in existing:
        have = _bill_columns()
        missing = [c for c in BILL_COLUMNS if c not in have]
        if missing:
            with op.batch_alter_table("bills") as batch:
                if "hold_placed_by" in missing:
                    batch.add_column(
                        sa.Column("hold_placed_by", sa.String(16), nullable=True)
                    )
                if "hold_facts" in missing:
                    batch.add_column(
                        sa.Column("hold_facts", sa.String(500), nullable=True)
                    )
    if "incoming_lien_waivers" not in existing:
        _create_incoming_lien_waivers()
    if "lien_notices" not in existing:
        _create_lien_notices()
    if "bill_hold_releases" not in existing:
        _create_bill_hold_releases()


def _create_incoming_lien_waivers() -> None:
    op.create_table(
        "incoming_lien_waivers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("bill_id", sa.Integer(), nullable=True),
        sa.Column("purchase_order_id", sa.Integer(), nullable=True),
        sa.Column("waiver_type", sa.String(length=24), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("through_date", sa.Date(), nullable=True),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("signed_by", sa.String(length=100), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["purchase_order_id"], ["purchase_orders.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_incoming_lien_waivers_id", "incoming_lien_waivers", ["id"], unique=False
    )
    op.create_index(
        "ix_incoming_lien_waivers_job_id",
        "incoming_lien_waivers",
        ["job_id"],
        unique=False,
    )
    op.create_index(
        "ix_incoming_lien_waivers_bill_id",
        "incoming_lien_waivers",
        ["bill_id"],
        unique=False,
    )
    op.create_index(
        "ix_incoming_lien_waivers_vendor_job",
        "incoming_lien_waivers",
        ["vendor_id", "job_id"],
        unique=False,
    )


def _create_lien_notices() -> None:
    op.create_table(
        "lien_notices",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("vendor_id", sa.Integer(), nullable=True),
        sa.Column("sender_name", sa.String(length=200), nullable=True),
        sa.Column("notice_kind", sa.String(length=24), nullable=False),
        sa.Column("notice_date", sa.Date(), nullable=True),
        sa.Column("received_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_lien_notices_id", "lien_notices", ["id"], unique=False)
    op.create_index("ix_lien_notices_job_id", "lien_notices", ["job_id"], unique=False)


def _create_bill_hold_releases() -> None:
    op.create_table(
        "bill_hold_releases",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=False),
        sa.Column("fact_key", sa.String(length=100), nullable=False),
        sa.Column("released_by", sa.String(length=150), nullable=True),
        sa.Column(
            "released_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_bill_hold_releases_id", "bill_hold_releases", ["id"], unique=False
    )
    op.create_index(
        "uq_bill_hold_releases_bill_fact",
        "bill_hold_releases",
        ["bill_id", "fact_key"],
        unique=True,
    )


def downgrade() -> None:
    # Dropping a table drops its indexes with it.
    existing = _tables()
    for table in ("bill_hold_releases", "lien_notices", "incoming_lien_waivers"):
        if table in existing:
            op.drop_table(table)
    if "bills" in existing:
        have = _bill_columns()
        drop = [c for c in BILL_COLUMNS if c in have]
        if drop:
            with op.batch_alter_table("bills") as batch:
                for col in drop:
                    batch.drop_column(col)
