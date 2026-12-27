"""api tokens may read tax forms (#1755): api_tokens.allow_tax_forms

A program that fills in tax forms had to ask for a token that can run
payroll. An administrator can tick "Can read tax forms" on a token of any
role instead: the forms' figures and PDFs, read only. Every token that
exists today starts without it.

Revision ID: d94b7c2e1755
Revises: b83e5d2c1729
Create Date: 2026-12-23
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d94b7c2e1755"
down_revision: Union[str, None] = "b83e5d2c1729"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMN = "allow_tax_forms"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if "api_tokens" not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns("api_tokens")}


def upgrade() -> None:
    present = _columns()
    if present and _COLUMN not in present:
        op.add_column(
            "api_tokens",
            sa.Column(_COLUMN, sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade() -> None:
    if _COLUMN in _columns():
        with op.batch_alter_table("api_tokens") as batch:
            batch.drop_column(_COLUMN)
