"""wages not paid in cash (#1729)

- earnings_types.non_cash, pay_stub_earnings.non_cash — the amount is added
  to the wages of the taxes switched on, and not to gross or net pay.
- earnings_types.shareholders_only and employees.scorp_shareholder — a type
  only for an employee marked as a more than 2% S corporation shareholder.
- benefit_codes.employer_subject_* and employer_box14_label — which taxes a
  code's employer side is subject to when it is taxable to the employee;
  group term life's by default (all but FUTA and SUTA).
- pay_stub_benefits.employer_taxable, employer_subject_*,
  employer_box14_label — the same, as the stub was figured.

Additive: every type is paid in cash, no employee is marked, and every stub
that exists keeps employer_taxable off, whatever its code says, because
nothing was taxed for it; its W-2 and returns stay as they were. Each column
is made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops them.

Revision ID: b83e5d2c1729
Revises: f17c4b9e2a60
Create Date: 2026-12-22
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b83e5d2c1729"
down_revision: Union[str, None] = "f17c4b9e2a60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# {column: on by default}; None = the box 14 label
_EMPLOYER = {
    "employer_subject_federal": True,
    "employer_subject_state": True,
    "employer_subject_local": True,
    "employer_subject_ss": True,
    "employer_subject_medicare": True,
    "employer_subject_futa": False,
    "employer_subject_suta": False,
    "employer_box14_label": None,
}
COLUMNS = {
    "earnings_types": {"non_cash": False, "shareholders_only": False},
    "pay_stub_earnings": {"non_cash": False},
    "employees": {"scorp_shareholder": False},
    "benefit_codes": _EMPLOYER,
    "pay_stub_benefits": {"employer_taxable": False, **_EMPLOYER},
}
# Indexes on an expression, which SQLite's rebuild of a table leaves out
# (reflection can't read them): put back after a column is dropped.
_NAME_INDEXES = {
    "earnings_types": ("uq_earnings_types_name_lower", "name"),
    "employees": ("uq_employees_employee_number_lower", "employee_number"),
}


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _have(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _column(name: str, on) -> sa.Column:
    if on is None:
        return sa.Column(name, sa.String(length=20), nullable=True)
    return sa.Column(
        name,
        sa.Boolean(),
        nullable=False,
        server_default=sa.true() if on else sa.false(),
    )


def _keep_the_index(table: str) -> None:
    if table in _NAME_INDEXES and _NAME_INDEXES[table][1] in _have(table):
        name, column = _NAME_INDEXES[table]
        op.create_index(
            name,
            table,
            [sa.text(f"lower({column})")],
            unique=True,
            if_not_exists=True,
        )


def upgrade() -> None:
    existing = _tables()
    for table, columns in COLUMNS.items():
        if table not in existing:
            continue
        have = _have(table)
        missing = {n: on for n, on in columns.items() if n not in have}
        if not missing:
            continue
        with op.batch_alter_table(table) as batch:
            for name, on in missing.items():
                batch.add_column(_column(name, on))
        _keep_the_index(table)


def downgrade() -> None:
    existing = _tables()
    for table, columns in COLUMNS.items():
        if table not in existing:
            continue
        have = _have(table)
        with op.batch_alter_table(table) as batch:
            for name in columns:
                if name in have:
                    batch.drop_column(name)
        _keep_the_index(table)
