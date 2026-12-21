"""an employee number: employees.employee_number (2.33.1)

The company's own number for an employee, as the company types it: text,
optional, unique among employees whatever its case (the unique index
uq_employees_employee_number_lower, on lower(employee_number); NULLs are
distinct in a unique index on SQLite and PostgreSQL alike, so any number
of employees may have none). Every employee that exists today starts with
none: the upgrade writes nothing and makes no number up.

Made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops the index and the column, and with it every number typed.

Revision ID: 7bbaa294d86e
Revises: e1568d2f7a3c
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7bbaa294d86e"
down_revision: Union[str, None] = "e1568d2f7a3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMN = "employee_number"
INDEX = "uq_employees_employee_number_lower"


def _employees(insp) -> bool:
    return "employees" in insp.get_table_names()


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not _employees(insp):
        return
    if COLUMN not in {c["name"] for c in insp.get_columns("employees")}:
        op.add_column(
            "employees", sa.Column(COLUMN, sa.String(length=20), nullable=True)
        )
    # IF NOT EXISTS: SQLite's reflection skips an expression index, so the
    # inspector cannot say whether it is there
    op.create_index(
        INDEX,
        "employees",
        [sa.text(f"lower({COLUMN})")],
        unique=True,
        if_not_exists=True,
    )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not _employees(insp):
        return
    op.drop_index(INDEX, table_name="employees", if_exists=True)
    if COLUMN in {c["name"] for c in insp.get_columns("employees")}:
        with op.batch_alter_table("employees") as batch:
            batch.drop_column(COLUMN)
