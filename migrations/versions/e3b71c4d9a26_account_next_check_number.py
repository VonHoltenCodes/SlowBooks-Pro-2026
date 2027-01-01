"""next check number (#1911): accounts.next_check_number

The number the next check written on a bank account takes. Until now it was
worked out each time as one past the highest number on the account, so a
transfer or an electronic payment saved with a number moved it and nobody
could set it when a new box of checks started.

The column is added empty for every account. Nothing is filled in here: the
first time an account's next number is asked for, the app works out the
number the old rule gives, keeps it, and from then on only a check moves it
(app/services/check_numbers.py). An account that never writes a check keeps
it empty.

Made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops the column, and with it every number a person set; the old
rule then answers from the entries again.

Revision ID: e3b71c4d9a26
Revises: 59cd1aaabaad
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e3b71c4d9a26"
down_revision: Union[str, None] = "59cd1aaabaad"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMN = "next_check_number"


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    present = _columns("accounts")
    if present and _COLUMN not in present:
        op.add_column("accounts", sa.Column(_COLUMN, sa.Integer(), nullable=True))


def downgrade() -> None:
    if _COLUMN in _columns("accounts"):
        with op.batch_alter_table("accounts") as batch:
            batch.drop_column(_COLUMN)
