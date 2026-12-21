"""an employee's full Social Security number, encrypted (#1654):
employees.ssn_enc

Fund offices identify a union member by the full number and year-end wage
forms carry it. The column holds it encrypted with the payroll key (the
scheme a direct-deposit account number uses), never the digits; the last
four stay in employees.ssn_last_four. Every employee that exists today
starts with none, so the upgrade writes nothing. Made only when missing
(books built by create_all upgrade as a no-op). Downgrade drops the column,
and with it every full number saved; the last four stay.

Revision ID: ef0e37ee346e
Revises: a1569c3e7d2b
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "ef0e37ee346e"
down_revision: Union[str, None] = "a1569c3e7d2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "employees" not in insp.get_table_names():
        return
    present = {c["name"] for c in insp.get_columns("employees")}
    if "ssn_enc" not in present:
        op.add_column("employees", sa.Column("ssn_enc", sa.Text(), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "employees" not in insp.get_table_names():
        return
    present = {c["name"] for c in insp.get_columns("employees")}
    if "ssn_enc" in present:
        with op.batch_alter_table("employees") as batch:
            batch.drop_column("ssn_enc")
