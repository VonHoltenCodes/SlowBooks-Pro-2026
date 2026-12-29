"""transaction_lines.deposit_position: the order a deposit lists its payments in

A deposit stamps each payment it takes (deposit_transaction_id) and lists
them oldest first. Make Deposits now sorts the payments waiting, and the
order chosen there is the order the deposit and its slip list them in
(#1908), so a stamped line can carry its place: deposit_position, 1 first.
It is empty on every line there is, and on a deposit made from a list
nobody sorted: those list their payments oldest first, as they always did,
and no row is rewritten. downgrade drops the column; the stamps stay.

Revision ID: a7d3f1c9e2b4
Revises: e5a8c1d7b3f2
Create Date: 2026-12-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7d3f1c9e2b4"
down_revision: Union[str, None] = "e5a8c1d7b3f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TABLE = "transaction_lines"
COLUMN = "deposit_position"


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    if COLUMN not in {c["name"] for c in insp.get_columns(TABLE)}:
        op.add_column(TABLE, sa.Column(COLUMN, sa.Integer(), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    if COLUMN in {c["name"] for c in insp.get_columns(TABLE)}:
        op.drop_column(TABLE, COLUMN)
