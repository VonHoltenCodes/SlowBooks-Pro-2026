"""can run payroll on a user (#2010): users.allow_payroll

An administrator can tick "Can run payroll" on a Bookkeeper's sign-in, as
on an API token since #755: that sign-in then reaches pay runs, tax forms,
benefits, deductions, union payroll and an employee's record and pay, and
is shown pay wherever the books show it. Every user that exists today
starts without it.

Revision ID: b2010a5e7c31
Revises: f1969d0e7a3b
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b2010a5e7c31"
down_revision: Union[str, None] = "f1969d0e7a3b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = "users"
_COLUMN = "allow_payroll"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if _TABLE not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(_TABLE)}


def upgrade() -> None:
    present = _columns()
    if present and _COLUMN not in present:
        op.add_column(
            _TABLE,
            sa.Column(_COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    if _COLUMN in _columns():
        with op.batch_alter_table(_TABLE) as batch:
            batch.drop_column(_COLUMN)
