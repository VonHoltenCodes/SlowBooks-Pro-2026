"""union payroll: the sheet's options at work in the pay run (#1654)

- time_entries.union_split_by_hand — the overtime rule's split was changed
  by hand and a recompute keeps it; FALSE for every entry today.
- time_entries.union_no_contribution — hours with deductions and no
  employer fund; FALSE for every entry today.
- time_entries.union_extras_json — the sheet extras chosen for the entry;
  NULL for every entry today.
- employees.union_step_hours — hours toward the next apprentice step.
- union_funds.member_chooses — a member-paid fund each member opts into;
  FALSE for every fund today (taken for everyone, as now).
- pay_stub_union_wages.line_kind, extra_name, taxable, days — what a wage
  line pays (minimum hours, a premium, an allowance); NULL for every line
  today (hours worked at the wage, as now).
- employee_union_fund_choices — the member-chosen funds an employee has on.
- pay_stub_union_steps — what processing a run did to an apprentice's
  step, so a void puts it back.

Additive: nothing that exists today changes. Each table and column is made
only when missing (books built by create_all upgrade as a no-op).
Downgrade drops them.

Revision ID: e4b7c2a9d130
Revises: d72f2630e918
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e4b7c2a9d130"
down_revision: Union[str, None] = "d72f2630e918"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHOICES = "employee_union_fund_choices"
STEPS = "pay_stub_union_steps"

COLUMNS = {
    "time_entries": [
        lambda: sa.Column(
            "union_split_by_hand",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        lambda: sa.Column(
            "union_no_contribution",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        lambda: sa.Column("union_extras_json", sa.Text(), nullable=True),
    ],
    "employees": [
        lambda: sa.Column("union_step_hours", sa.Numeric(10, 2), nullable=True),
    ],
    "union_funds": [
        lambda: sa.Column(
            "member_chooses", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    ],
    "pay_stub_union_wages": [
        lambda: sa.Column("line_kind", sa.String(length=16), nullable=True),
        lambda: sa.Column("extra_name", sa.String(length=120), nullable=True),
        lambda: sa.Column("taxable", sa.Boolean(), nullable=True),
        lambda: sa.Column("days", sa.Integer(), nullable=True),
    ],
}


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    existing = _tables()
    for table, makers in COLUMNS.items():
        if table not in existing:
            continue
        have = _columns(table)
        cols = [m() for m in makers]
        cols = [c for c in cols if c.name not in have]
        if not cols:
            continue
        with op.batch_alter_table(table) as batch:
            for c in cols:
                batch.add_column(c)
    if CHOICES not in existing:
        op.create_table(
            CHOICES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("employee_id", sa.Integer(), nullable=False),
            sa.Column("fund_id", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["employee_id"], ["employees.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["fund_id"], ["union_funds.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "employee_id", "fund_id", name="uq_employee_union_fund"
            ),
        )
        op.create_index(f"ix_{CHOICES}_id", CHOICES, ["id"])
        op.create_index(f"ix_{CHOICES}_employee_id", CHOICES, ["employee_id"])
    if STEPS not in existing:
        op.create_table(
            STEPS,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("employee_id", sa.Integer(), nullable=False),
            sa.Column("hours_before", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_credited", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_after", sa.Numeric(10, 2), nullable=False),
            sa.Column("from_classification_id", sa.Integer(), nullable=True),
            sa.Column("to_classification_id", sa.Integer(), nullable=True),
            sa.Column("from_name", sa.String(length=120), nullable=True),
            sa.Column("to_name", sa.String(length=120), nullable=True),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
            sa.ForeignKeyConstraint(
                ["from_classification_id"], ["union_classifications.id"]
            ),
            sa.ForeignKeyConstraint(
                ["to_classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(f"ix_{STEPS}_id", STEPS, ["id"])
        op.create_index(f"ix_{STEPS}_pay_stub_id", STEPS, ["pay_stub_id"])


def downgrade() -> None:
    existing = _tables()
    for table in (STEPS, CHOICES):
        if table in existing:
            op.drop_table(table)
    for table, makers in COLUMNS.items():
        if table not in existing:
            continue
        have = _columns(table)
        names = [m().name for m in makers]
        names = [n for n in names if n in have]
        if not names:
            continue
        with op.batch_alter_table(table) as batch:
            for n in names:
                batch.drop_column(n)
