"""an api token may be limited to an API pack (#1792): api_tokens.pack

An administrator can limit a token to one of the app's API packs (tax
preparation, payroll servicer): it may then call the pack's operations and no
others. The column holds the pack's key. Every token that exists today has
none, and works as it did.

Going back, a token limited to a pack is revoked: the version before this one
does not know the limit, and would let the token do everything its role may.

Revision ID: e1792a7c3b50
Revises: d94b7c2e1755
Create Date: 2026-12-24
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e1792a7c3b50"
down_revision: Union[str, None] = "d94b7c2e1755"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COLUMN = "pack"


def _columns() -> set[str]:
    insp = sa.inspect(op.get_bind())
    if "api_tokens" not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns("api_tokens")}


def upgrade() -> None:
    present = _columns()
    if present and _COLUMN not in present:
        op.add_column("api_tokens", sa.Column(_COLUMN, sa.String(50), nullable=True))


def downgrade() -> None:
    if _COLUMN in _columns():
        tokens = sa.table(
            "api_tokens",
            sa.column("is_active", sa.Boolean()),
            sa.column(_COLUMN, sa.String()),
        )
        op.execute(
            tokens.update()
            .where(tokens.c[_COLUMN].isnot(None))
            .values(is_active=sa.false())
        )
        with op.batch_alter_table("api_tokens") as batch:
            batch.drop_column(_COLUMN)
