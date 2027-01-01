"""hide donor identity (#1969): api_tokens.hide_donor_identity and
users.hide_donor_identity

An administrator can tick "Hide donor identity" on an API token, or on a
Read-only user: donor and customer records and the donor-level reports are
then refused, and everywhere else a donor's name would appear the answer
says "Donor" and the donor's number. Every token and user that exists
today starts without it.

Revision ID: f1969d0e7a3b
Revises: d2b7f39a6c15
Create Date: 2026-12-31
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1969d0e7a3b"
down_revision: Union[str, None] = "d2b7f39a6c15"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMN = "hide_donor_identity"
_TABLES = ("api_tokens", "users")


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    for table in _TABLES:
        present = _columns(table)
        if present and _COLUMN not in present:
            op.add_column(
                table,
                sa.Column(
                    _COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()
                ),
            )


def downgrade() -> None:
    for table in _TABLES:
        if _COLUMN in _columns(table):
            with op.batch_alter_table(table) as batch:
                batch.drop_column(_COLUMN)
