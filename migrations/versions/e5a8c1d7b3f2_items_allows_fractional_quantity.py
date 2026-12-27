"""items.allows_fractional_quantity: an item that takes whole quantities only

Every quantity is a decimal, and a company that sells by the each never
wants 2.5 of one. An item now says whether a line may carry a fraction of
it: allows_fractional_quantity, on for every item there is and for a new
one unless the company's settings say otherwise, set from the item form.
Nothing changes for a company that touches no setting. downgrade drops the
column; no quantity was ever rounded, so nothing else is undone.

Revision ID: e5a8c1d7b3f2
Revises: d1b4f7e2a9c6
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e5a8c1d7b3f2"
down_revision: Union[str, None] = "d1b4f7e2a9c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


COLUMN = "allows_fractional_quantity"


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "items" not in insp.get_table_names():
        return
    if COLUMN not in {c["name"] for c in insp.get_columns("items")}:
        op.add_column(
            "items",
            sa.Column(COLUMN, sa.Boolean(), nullable=False, server_default=sa.true()),
        )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "items" not in insp.get_table_names():
        return
    if COLUMN in {c["name"] for c in insp.get_columns("items")}:
        op.drop_column("items", COLUMN)
