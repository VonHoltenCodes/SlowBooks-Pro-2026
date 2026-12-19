"""bank_rules: a description pattern, joined to the payee pattern by AND or OR

A bank rule matched the statement line's payee alone. Some banks print the
part that tells two charges apart only in the description: a city's
utility debits all carry one payee and name the meter in the description,
and a feed's cleaned-up payee ("Avista Utilities") drops the service
address the description keeps. From here a rule may also have a pattern for
the description, with its own match type, joined to the payee pattern by
"and" (both must match) or "or" (either may); "none" is the payee alone.

Three columns. description_join is NOT NULL with a server default of
'none', so every rule there is keeps matching exactly what it matched
before; the pattern and its match type are nullable. Idempotent (a database
built by create_all already has them). Downgrade drops them: the older
build reads the payee only, which is what a 'none' rule does.

Revision ID: d3a5f19c0e42
Revises: c2a7e4b9d1f3
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d3a5f19c0e42"
down_revision: Union[str, None] = "c2a7e4b9d1f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "bank_rules"


def _columns():
    return [
        sa.Column("description_pattern", sa.String(200), nullable=True),
        sa.Column("description_rule_type", sa.String(20), nullable=True),
        sa.Column(
            "description_join", sa.String(10), nullable=False, server_default="none"
        ),
    ]


def _have(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    have = _have(insp)
    missing = [c for c in _columns() if c.name not in have]
    if not missing:
        return
    with op.batch_alter_table(TABLE) as batch:
        for col in missing:
            batch.add_column(col)


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    have = _have(insp)
    gone = [c.name for c in _columns() if c.name in have]
    if not gone:
        return
    with op.batch_alter_table(TABLE) as batch:
        for name in gone:
            batch.drop_column(name)
