"""budgets by fiscal period (#1504, part 4)

A budget row held one account's amount for one calendar month of a year
(budgets.month NOT NULL, unique on account, year and month). On a period
fiscal calendar (13 four-week periods, 4-4-5, 4-5-4, 5-4-4) a budget is
entered per fiscal period instead, so:

1. budgets.period (Integer, nullable): a budget by period's period number;
   its year is the fiscal year's name (FY2026 is 2026).
2. budgets.month becomes nullable: a row by period has no month.
3. uq_budget_account_year_period: one amount per account, year and period,
   beside the month key, which stays as it is (NULL months never collide).

Every existing row is a monthly budget and is left exactly as it is: its
year, month and amount are untouched and its period is NULL. Idempotent (a
database built by create_all already has the column). Batch mode rebuilds
the table on SQLite and alters it in place on PostgreSQL.

Downgrade: the month column cannot hold a budget by period, so the rows by
period are deleted (said in the log), then the key and the column are
dropped and month is NOT NULL again. Monthly rows come back unchanged.

Revision ID: b1504a7c3e91
Revises: c1501d7a4e2b
Create Date: 2026-12-13
"""

import logging
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b1504a7c3e91"
down_revision: Union[str, None] = "c1501d7a4e2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "budgets"
KEY = "uq_budget_account_year_period"

logger = logging.getLogger("alembic.runtime.migration")


def _columns(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names() or "period" in _columns(insp):
        return
    with op.batch_alter_table(TABLE) as batch:
        batch.add_column(sa.Column("period", sa.Integer(), nullable=True))
        batch.alter_column("month", existing_type=sa.Integer(), nullable=True)
        batch.create_unique_constraint(KEY, ["account_id", "year", "period"])


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if TABLE not in insp.get_table_names() or "period" not in _columns(insp):
        return
    gone = bind.execute(
        sa.text(f"DELETE FROM {TABLE} WHERE period IS NOT NULL")
    ).rowcount
    if gone:
        logger.info("Deleted %s budget amount(s) entered by fiscal period.", gone)
    keys = {u["name"] for u in insp.get_unique_constraints(TABLE)}
    with op.batch_alter_table(TABLE) as batch:
        if KEY in keys:
            batch.drop_constraint(KEY, type_="unique")
        batch.drop_column("period")
        batch.alter_column("month", existing_type=sa.Integer(), nullable=False)
