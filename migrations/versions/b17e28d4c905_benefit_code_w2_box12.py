"""benefit codes: the W-2 box 12 code of each side (#1728)

- benefit_codes.w2_box12_employee, w2_box12_employer — the IRS box 12 code
  the employee's and the employer's amounts are reported under; NULL = not
  in box 12.

The standard codes a company already has are filled in where both are empty:
401K gets D (employee), ROTH401K AA (employee), GTL C (employer), HSA W (both).
They are found by their exact code; every other code is left alone. Each
column is added only when missing. Downgrade drops them.

Revision ID: b17e28d4c905
Revises: f17c4b9e2a60
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b17e28d4c905"
down_revision: Union[str, None] = "f17c4b9e2a60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "benefit_codes"
COLUMNS = ("w2_box12_employee", "w2_box12_employer")
# code: (employee side, employer side, category), as the presets have them.
# A code of the same name with another category is someone's own (an
# after-tax "HSA" is not box 12 code W) and is left alone.
STANDARD = {
    "401K": ("D", None, "pretax"),
    "ROTH401K": ("AA", None, "posttax"),
    "GTL": (None, "C", None),
    "HSA": ("W", "W", "pretax"),
}


def _columns() -> set:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    have = _columns()
    if not have:
        return
    missing = [c for c in COLUMNS if c not in have]
    if missing:
        with op.batch_alter_table(TABLE) as batch:
            for column in missing:
                batch.add_column(sa.Column(column, sa.String(length=2), nullable=True))
    codes = sa.table(
        TABLE,
        sa.column("code"),
        sa.column("category"),
        *(sa.column(c) for c in COLUMNS),
    )
    for code, (employee, employer, category) in STANDARD.items():
        update = codes.update().where(
            codes.c.code == code,
            codes.c.w2_box12_employee.is_(None),
            codes.c.w2_box12_employer.is_(None),
        )
        if category:
            update = update.where(codes.c.category == category)
        op.execute(
            update.values(w2_box12_employee=employee, w2_box12_employer=employer)
        )


def downgrade() -> None:
    have = _columns()
    drop = [c for c in COLUMNS if c in have]
    if drop:
        with op.batch_alter_table(TABLE) as batch:
            for column in drop:
                batch.drop_column(column)
