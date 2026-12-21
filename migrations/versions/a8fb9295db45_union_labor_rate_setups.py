"""union payroll, piece 4: labor rate sheet setups (#1654)

- union_labor_rate_setups — the contractor's own burden figures the labor
  rate sheet for change orders is figured with: payroll tax percents,
  workers' compensation (with overrides per classification), general
  liability insurance, added lines, overhead and profit; one per general
  contractor or per year, one of them the default; and the rate sheet it
  was last printed from.

Additive: nothing that exists today changes. The table is made only when
missing (books built by create_all upgrade as a no-op). Downgrade drops it.

Revision ID: a8fb9295db45
Revises: d72f2630e918
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a8fb9295db45"
down_revision: Union[str, None] = "d72f2630e918"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "union_labor_rate_setups"


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if TABLE in _tables():
        return
    pct = sa.Numeric(8, 4)
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "is_default", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("prepared_for", sa.String(length=200), nullable=True),
        sa.Column("ss_percent", pct, nullable=False, server_default="0"),
        sa.Column("medicare_percent", pct, nullable=False, server_default="0"),
        sa.Column("futa_percent", pct, nullable=False, server_default="0"),
        sa.Column("suta_percent", pct, nullable=False, server_default="0"),
        sa.Column("wc_percent", pct, nullable=False, server_default="0"),
        sa.Column(
            "wc_include_overtime_premium",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("wc_overrides_json", sa.Text(), nullable=True),
        sa.Column("gl_percent", pct, nullable=False, server_default="0"),
        sa.Column(
            "gl_base", sa.String(length=16), nullable=False, server_default="wages"
        ),
        sa.Column("extra_lines_json", sa.Text(), nullable=True),
        sa.Column("overhead_percent", pct, nullable=False, server_default="0"),
        sa.Column("profit_percent", pct, nullable=False, server_default="0"),
        sa.Column(
            "profit_base",
            sa.String(length=20),
            nullable=False,
            server_default="subtotal",
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_sheet_id", sa.Integer(), nullable=True),
        sa.Column("last_sheet_label", sa.String(length=120), nullable=True),
        sa.Column("last_local_name", sa.String(length=120), nullable=True),
        sa.Column("last_printed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_union_labor_rate_setup_name"),
    )
    op.create_index(f"ix_{TABLE}_id", TABLE, ["id"])


def downgrade() -> None:
    if TABLE in _tables():
        op.drop_table(TABLE)
