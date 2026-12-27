"""pay_runs.prior_state_tables: the states a person chose to figure with an
earlier year's tables

A pay run dated in a year SlowBooks Pro had no tables of for a work or
withholding state was refused outright (#835), so payroll stopped for a
business in a state that had not published yet. From here a person may
tick to figure that state with the newest tables SlowBooks Pro keeps for it
(#1590); the federal schedules stay the pay date's year. The run records
the choice: which states, and the year of the tables each was figured with
("ID:2026,IL:2026").

One nullable column. Every run already there was figured with its own
year's tables or the nearest earlier year's, so it starts with none.
Idempotent (a database built by create_all already has the column).
Downgrade drops it: the older build refuses such a run, and a run already
made keeps its figures.

Revision ID: f3c8a2d6b190
Revises: e7b3c1d9a5f2
Create Date: 2026-12-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f3c8a2d6b190"
down_revision: Union[str, None] = "e7b3c1d9a5f2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "pay_runs"
COLUMN = "prior_state_tables"


def _have(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names() or COLUMN in _have(insp):
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column(COLUMN, sa.String(200), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names() or COLUMN not in _have(insp):
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.drop_column(COLUMN)
