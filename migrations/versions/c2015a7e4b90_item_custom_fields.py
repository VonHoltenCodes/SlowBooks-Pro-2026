"""custom fields on items (#2015): items.custom1 to items.custom5

An item carries up to five plain-text values of the company's own, each up
to 200 characters: a warehouse bin, a shelf, a supplier's part number. The
company names the fields it uses in Settings, and the names and the choice
of where a field prints are settings, not columns. Every item that exists
today has all five empty, and nothing on screen or on paper changes until a
field is named.

Added only when missing (books built by create_all upgrade as a no-op).
Downgrade drops the five columns, and with them every value typed into a
custom field; the names and the print choices stay in the settings, unused.

Revision ID: c2015a7e4b90
Revises: e3b71c4d9a26
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2015a7e4b90"
down_revision: Union[str, None] = "e3b71c4d9a26"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMNS = ("custom1", "custom2", "custom3", "custom4", "custom5")


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    present = _columns("items")
    if not present:
        return
    for column in _COLUMNS:
        if column not in present:
            op.add_column(
                "items", sa.Column(column, sa.String(length=200), nullable=True)
            )


def downgrade() -> None:
    present = _columns("items")
    for column in reversed(_COLUMNS):
        if column in present:
            with op.batch_alter_table("items") as batch:
                batch.drop_column(column)
