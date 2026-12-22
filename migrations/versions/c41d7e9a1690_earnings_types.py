"""earnings types: pay items a company sets up itself (#1690)

- earnings_types — a named pay item: how it is figured (hours × rate, with
  a multiplier, a flat amount, an amount typed on the run), which of the
  seven taxes apply to it, its expense account (NULL = the run's gross
  wages account), whether its hours count toward overtime, an optional W-2
  box 14 label, active or not. Names are unique whatever their case.
- pay_stub_earnings — a line of one type on one pay stub, with the type's
  name, switches and account as they were when the stub was figured.

Additive: both tables start empty, nothing that exists today changes, and a
stub with no such lines is figured, posted and printed as before. Each
table is made only when missing (books built by create_all upgrade as a
no-op). Downgrade drops them.

Revision ID: c41d7e9a1690
Revises: a657e16ad0d5
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c41d7e9a1690"
down_revision: Union[str, None] = "a657e16ad0d5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TYPES = "earnings_types"
LINES = "pay_stub_earnings"
NAME_INDEX = "uq_earnings_types_name_lower"


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _switches() -> list:
    names = ("federal", "state", "local", "ss", "medicare", "futa", "suta")
    return [
        sa.Column(
            f"subject_{n}", sa.Boolean(), nullable=False, server_default=sa.true()
        )
        for n in names
    ] + [
        sa.Column(
            "counts_overtime",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        )
    ]


def upgrade() -> None:
    existing = _tables()
    if TYPES not in existing:
        op.create_table(
            TYPES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=60), nullable=False),
            sa.Column("calc_method", sa.String(length=20), nullable=False),
            sa.Column("multiplier", sa.Numeric(8, 4), nullable=True),
            sa.Column("flat_amount", sa.Numeric(15, 2), nullable=True),
            *_switches(),
            sa.Column("expense_account_id", sa.Integer(), nullable=True),
            sa.Column("w2_box14_label", sa.String(length=20), nullable=True),
            sa.Column(
                "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
            ),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=True,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(["expense_account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(f"ix_{TYPES}_id", TYPES, ["id"])
        op.create_index(NAME_INDEX, TYPES, [sa.text("lower(name)")], unique=True)
    if LINES not in existing:
        op.create_table(
            LINES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("earnings_type_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=60), nullable=False),
            sa.Column("calc_method", sa.String(length=20), nullable=False),
            sa.Column("hours", sa.Numeric(10, 2), nullable=True),
            sa.Column("rate", sa.Numeric(12, 4), nullable=True),
            sa.Column("multiplier", sa.Numeric(8, 4), nullable=True),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            *_switches(),
            sa.Column("expense_account_id", sa.Integer(), nullable=True),
            sa.Column("w2_box14_label", sa.String(length=20), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["earnings_type_id"], [f"{TYPES}.id"]),
            sa.ForeignKeyConstraint(["expense_account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        for column in ("id", "pay_stub_id", "earnings_type_id"):
            op.create_index(f"ix_{LINES}_{column}", LINES, [column])


def downgrade() -> None:
    existing = _tables()
    for table in (LINES, TYPES):
        if table in existing:
            op.drop_table(table)
