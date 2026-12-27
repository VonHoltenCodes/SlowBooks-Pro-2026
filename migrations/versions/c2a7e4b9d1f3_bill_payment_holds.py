"""bills.on_hold and bills.hold_reason: AP bill payment holds

Adds a boolean `on_hold` flag (default false) and an optional `hold_reason`
note on `bills` so accounts payable staff can prevent disputed or pending
bills from being selected or paid in Pay Bills until the hold is explicitly
released.

Idempotent: safe on databases built directly with create_all(). Uses
batch_alter_table so SQLite rebuilds cleanly and PostgreSQL alters in place.

Revision ID: c2a7e4b9d1f3
Revises: b1504a7c3e91
Create Date: 2026-12-15
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2a7e4b9d1f3"
down_revision: Union[str, None] = "b1504a7c3e91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "bills"


def _columns(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    cols = _columns(insp)
    with op.batch_alter_table(TABLE) as batch:
        if "on_hold" not in cols:
            batch.add_column(
                sa.Column(
                    "on_hold",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "hold_reason" not in cols:
            batch.add_column(sa.Column("hold_reason", sa.String(500), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    cols = _columns(insp)
    with op.batch_alter_table(TABLE) as batch:
        if "hold_reason" in cols:
            batch.drop_column("hold_reason")
        if "on_hold" in cols:
            batch.drop_column("on_hold")
