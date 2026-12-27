"""leases: a recurring invoice names the lease it bills, its lines say which
they are, and a lease keeps how it is billed (#1631)

- recurring_invoices.lease_id takes the place of leases.recurring_invoice_id.
  The tie sits on the schedule, so it goes when the schedule is deleted: a
  SQLite file reuses a deleted row's id and does not act on ON DELETE, and
  the id a lease kept could come to name another customer's schedule.
- recurring_invoice_lines.lease_role: 'rent' or 'recoveries' on the lines the
  lease writes, so a changed item changes the line it was on.
- leases.prorate: part-months are billed by the day (true for every lease
  unless it says otherwise).
- leases.billed_through: the last day the lease's bills have covered.

A schedule already tied keeps its tie, and its lines are named by the lease's
items. Downgrade puts the column back on the lease.

Revision ID: d4b91c7e1631
Revises: b7e2a4c61d90
Create Date: 2026-12-26
"""

from datetime import timedelta
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4b91c7e1631"
down_revision: Union[str, None] = "b7e2a4c61d90"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEX = "ix_recurring_invoices_lease_id"
LEASE_FK = "fk_recurring_invoices_lease_id"
SCHEDULE_FK = "fk_leases_recurring_invoice_id"


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def upgrade() -> None:
    have = _columns("leases")
    if "prorate" not in have:
        op.add_column(
            "leases",
            sa.Column(
                "prorate", sa.Boolean(), nullable=False, server_default=sa.true()
            ),
        )
    if "billed_through" not in have:
        op.add_column("leases", sa.Column("billed_through", sa.Date(), nullable=True))
    if "lease_role" not in _columns("recurring_invoice_lines"):
        op.add_column(
            "recurring_invoice_lines",
            sa.Column("lease_role", sa.String(length=12), nullable=True),
        )
    if "lease_id" not in _columns("recurring_invoices"):
        if _sqlite():
            # with its REFERENCES clause in one statement, so the table is
            # not rebuilt (as transactions.vendor_id was added)
            op.execute(
                "ALTER TABLE recurring_invoices ADD COLUMN lease_id INTEGER "
                "REFERENCES leases (id) ON DELETE SET NULL"
            )
        else:
            op.add_column(
                "recurring_invoices", sa.Column("lease_id", sa.Integer(), nullable=True)
            )
            op.create_foreign_key(
                LEASE_FK,
                "recurring_invoices",
                "leases",
                ["lease_id"],
                ["id"],
                ondelete="SET NULL",
            )
        op.create_index(INDEX, "recurring_invoices", ["lease_id"], unique=True)
    if "recurring_invoice_id" in _columns("leases"):
        _move_the_ties()
        if _sqlite():
            with op.batch_alter_table("leases") as batch:
                batch.drop_column("recurring_invoice_id")
        else:
            op.drop_column("leases", "recurring_invoice_id")


def _move_the_ties() -> None:
    # only a schedule that is the lease's own tenant's
    op.execute(
        "UPDATE recurring_invoices SET lease_id = (SELECT l.id FROM leases l "
        "WHERE l.recurring_invoice_id = recurring_invoices.id "
        "AND l.customer_id = recurring_invoices.customer_id) "
        "WHERE lease_id IS NULL"
    )
    # one that has billed went a month at a time from its first bill's day:
    # it is billed up to its next one. Bills are for calendar months now, so
    # its steps hold to the first; and only a move-out ends them, where the
    # end of the term had.
    schedules = sa.table(
        "recurring_invoices",
        sa.column("id", sa.Integer),
        sa.column("lease_id", sa.Integer),
        sa.column("start_date", sa.Date),
        sa.column("next_due", sa.Date),
        sa.column("end_date", sa.Date),
        sa.column("invoices_created", sa.Integer),
    )
    leases = sa.table(
        "leases",
        sa.column("id", sa.Integer),
        sa.column("move_out_date", sa.Date),
        sa.column("billed_through", sa.Date),
    )
    bind = op.get_bind()
    for r in bind.execute(
        sa.select(schedules).where(schedules.c.lease_id.isnot(None))
    ).fetchall():
        bind.execute(
            schedules.update()
            .where(schedules.c.id == r.id)
            .values(
                start_date=r.start_date.replace(day=1),
                end_date=sa.select(leases.c.move_out_date)
                .where(leases.c.id == r.lease_id)
                .scalar_subquery(),
            )
        )
        if r.invoices_created:
            bind.execute(
                leases.update()
                .where(leases.c.id == r.lease_id)
                .values(billed_through=r.next_due - timedelta(days=1))
            )
    for role, column in (
        ("rent", "rent_item_id"),
        ("recoveries", "recoveries_item_id"),
    ):
        # the first line on the item; another line on it is the bookkeeper's
        op.execute(
            f"UPDATE recurring_invoice_lines SET lease_role = '{role}' WHERE id IN ("
            "SELECT MIN(n.id) FROM recurring_invoice_lines n "
            "JOIN recurring_invoices r ON r.id = n.recurring_invoice_id "
            f"JOIN leases l ON l.id = r.lease_id AND l.{column} = n.item_id "
            "GROUP BY r.id)"
        )


def downgrade() -> None:
    if "recurring_invoice_id" not in _columns("leases"):
        with op.batch_alter_table("leases") as batch:
            batch.add_column(sa.Column("recurring_invoice_id", sa.Integer()))
            batch.create_foreign_key(
                SCHEDULE_FK,
                "recurring_invoices",
                ["recurring_invoice_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch.create_unique_constraint(
                "uq_leases_recurring_invoice_id", ["recurring_invoice_id"]
            )
        op.execute(
            "UPDATE leases SET recurring_invoice_id = (SELECT r.id "
            "FROM recurring_invoices r WHERE r.lease_id = leases.id)"
        )
    if "lease_id" in _columns("recurring_invoices"):
        op.drop_index(INDEX, table_name="recurring_invoices")
        if _sqlite():
            # a column with a REFERENCES clause needs the table rebuilt
            with op.batch_alter_table("recurring_invoices") as batch:
                batch.drop_column("lease_id")
        else:
            op.drop_column("recurring_invoices", "lease_id")
    if "lease_role" in _columns("recurring_invoice_lines"):
        op.drop_column("recurring_invoice_lines", "lease_role")
    for name in ("billed_through", "prorate"):
        if name in _columns("leases"):
            op.drop_column("leases", name)
