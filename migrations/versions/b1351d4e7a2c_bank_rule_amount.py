"""bank_rules amount_min, amount_max, amount_direction: a rule's amount

A bank rule matched on its payee pattern alone, so every line from one
merchant was filed one way, and one merchant often bills two things (a
monthly plan and one-off purchases). A rule can now also ask for an amount:
the smallest and the largest amount it matches, compared without the sign
to the cent (the same figure in both is that amount exactly), and the
direction, money in or money out. All nullable: a rule with none of them
matches any amount, exactly as before.

Idempotent, column by column (a database built by create_all already has
them). Batch mode adds them on SQLite and PostgreSQL alike; downgrade drops
what is there.

Revision ID: b1351d4e7a2c
Revises: c1206a3f5d7b
Create Date: 2026-12-09
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b1351d4e7a2c"
down_revision: Union[str, None] = "c1206a3f5d7b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "bank_rules"
COLUMNS = ("amount_min", "amount_max", "amount_direction")


def _have(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def _column(name: str) -> sa.Column:
    if name == "amount_direction":
        return sa.Column(name, sa.String(3), nullable=True)
    return sa.Column(name, sa.Numeric(15, 2), nullable=True)


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    have = _have(insp)
    missing = [c for c in COLUMNS if c not in have]
    if not missing:
        return
    with op.batch_alter_table(TABLE) as batch:
        for name in missing:
            batch.add_column(_column(name))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    present = [c for c in COLUMNS if c in _have(insp)]
    if not present:
        return
    with op.batch_alter_table(TABLE) as batch:
        for name in present:
            batch.drop_column(name)
