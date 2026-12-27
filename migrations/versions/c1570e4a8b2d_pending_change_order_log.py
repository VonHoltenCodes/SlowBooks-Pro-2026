"""the pending change order log (#1570)

- change_orders.sent_to, change_orders.sent_on — who a priced change went
  to and the day it went.
- change_orders.notes — the contractor's own notes on it.

A potential or owner change order in draft or pending is already the app's
"priced, not yet approved" record, so the log is these columns on it, not a
table of its own. The new "withdrawn" status is a word in the status column,
which needs no change.

Additive: every change order already in the books keeps its figures and its
status, with the three columns empty. Each column is made only when missing
(books built by create_all upgrade as a no-op). Downgrade drops them; a
withdrawn change order reads as rejected, the nearest status the older
program knows.

Revision ID: c1570e4a8b2d
Revises: b1231f7a9c2e
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1570e4a8b2d"
down_revision: Union[str, None] = "b1231f7a9c2e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMNS = ("sent_to", "sent_on", "notes")


def _have() -> set:
    insp = sa.inspect(op.get_bind())
    if "change_orders" not in insp.get_table_names():
        return set(COLUMNS)
    return {c["name"] for c in insp.get_columns("change_orders")}


def upgrade() -> None:
    have = _have()
    missing = [c for c in COLUMNS if c not in have]
    if not missing:
        return
    with op.batch_alter_table("change_orders") as batch:
        if "sent_to" in missing:
            batch.add_column(sa.Column("sent_to", sa.String(200), nullable=True))
        if "sent_on" in missing:
            batch.add_column(sa.Column("sent_on", sa.Date(), nullable=True))
        if "notes" in missing:
            batch.add_column(sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "change_orders" not in insp.get_table_names():
        return
    op.execute(
        sa.text(
            "UPDATE change_orders SET status = 'rejected' WHERE status = 'withdrawn'"
        )
    )
    have = {c["name"] for c in insp.get_columns("change_orders")}
    present = [c for c in COLUMNS if c in have]
    if present:
        with op.batch_alter_table("change_orders") as batch:
            for name in present:
                batch.drop_column(name)
