"""w2_box12_amounts: a W-2 box 12 amount entered for an employee and a year (#1924)

2026 W-2s have box 12 code TT, the year's qualified overtime. It is not a
benefit line on a pay stub, which is where every other box 12 amount comes
from: whoever runs payroll works it out and enters it, one amount for an
employee, a year and a code.

- w2_box12_amounts: employee, year, code, amount; one row for an employee,
  a year and a code.

Nothing is backfilled: there is no earlier record of such an amount. The
table is made only when missing. Downgrade drops it.

Revision ID: c9246e1f7a30
Revises: a7d3f1c9e2b4
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c9246e1f7a30"
down_revision: Union[str, None] = "a7d3f1c9e2b4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "w2_box12_amounts"


def upgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "employee_id", sa.Integer(), sa.ForeignKey("employees.id"), nullable=False
        ),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=2), nullable=False),
        sa.Column("amount", sa.Numeric(15, 2), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "employee_id", "year", "code", name="uq_w2_box12_amount_emp_year_code"
        ),
    )
    for column in ("id", "employee_id"):
        op.create_index(f"ix_{TABLE}_{column}", TABLE, [column])


def downgrade() -> None:
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
