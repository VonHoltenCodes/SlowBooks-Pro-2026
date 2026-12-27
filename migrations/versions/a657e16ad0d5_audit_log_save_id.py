"""which save wrote an audit row: audit_log.save_id (2.33.1)

Every audit row one save writes (one request, or one commit outside a
request) carries the same random id, so a record's Activity shows one save
as one entry however long it took, and two quick saves as two. Text,
optional; no index (nothing filters on it: Activity groups the rows it has
already read). Every row that exists today keeps none and is grouped by the
clock as before: the upgrade writes nothing.

Made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops the column, and with it which save wrote each row.

Revision ID: a657e16ad0d5
Revises: 7bbaa294d86e
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a657e16ad0d5"
down_revision: Union[str, None] = "7bbaa294d86e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "audit_log"
COLUMN = "save_id"


def _columns(insp) -> set[str] | None:
    if TABLE not in insp.get_table_names():
        return None
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    columns = _columns(sa.inspect(op.get_bind()))
    if columns is None or COLUMN in columns:
        return
    op.add_column(TABLE, sa.Column(COLUMN, sa.String(length=32), nullable=True))


def downgrade() -> None:
    columns = _columns(sa.inspect(op.get_bind()))
    if columns is None or COLUMN not in columns:
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_column(COLUMN)
