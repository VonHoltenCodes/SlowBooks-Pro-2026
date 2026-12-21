"""contacts: a vendor's contact receives purchase orders (#1231)

A customer's contact says which emailed documents it is copied on; a
vendor's contact had no such boxes, for nothing was emailed to a vendor.
A purchase order can now be emailed to its vendor, and a vendor's contact
says whether it is copied: contacts.receives_purchase_orders, false on
every contact already in the books.

Idempotent (a database built by create_all already has the column).

Revision ID: c2331a1e5f01
Revises: a1569c3e7d2b
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2331a1e5f01"
down_revision: Union[str, None] = "a1569c3e7d2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMN = "receives_purchase_orders"


def _columns() -> set:
    insp = sa.inspect(op.get_bind())
    if "contacts" not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns("contacts")}


def upgrade() -> None:
    have = _columns()
    if not have or COLUMN in have:
        return
    # a plain ADD COLUMN: the table keeps its one-owner check as it is
    op.add_column(
        "contacts",
        sa.Column(COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    if COLUMN in _columns():
        op.drop_column("contacts", COLUMN)
