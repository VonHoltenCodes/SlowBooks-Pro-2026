"""tax_worksheets, tax_lines, tax_line_assignments: a company's own tax lines

The tax report totalled the books by tax lines fixed in the software:
Schedule C, or page 1 of Form 1065, 1120 or 1120-S as the entity type
chose (#488), with one free-text mapping per account to move it. A company
that files something else, or whose form changed, had no way to get its
year-end figures. From here each worksheet is the company's to edit (#1574):
rename, add, remove and reorder lines, and put each income, cost of goods
sold and expense account on a line, or on none.

Three new tables, empty. A worksheet with no row is its starting set
exactly as SlowBooks Pro ships it: the same lines, the same default line
for every account, and the mappings saved before (tax_category_mappings,
kept as they are) read exactly as before, so a company's report shows the
same figures after the upgrade until someone changes a line. The first
change saves the worksheet.

Idempotent (a database built by create_all already has the tables).
Downgrade drops the three tables: the older build reads the mappings,
which this one never rewrites except through their own route.

Revision ID: a7d4e2c9b315
Revises: f3c8a2d6b190
Create Date: 2026-12-17
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7d4e2c9b315"
down_revision: Union[str, None] = "f3c8a2d6b190"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    have = set(insp.get_table_names())
    if "tax_worksheets" not in have:
        op.create_table(
            "tax_worksheets",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("slug", sa.String(length=20), nullable=False),
            sa.Column("starting_set", sa.String(length=30), nullable=False),
            sa.Column(
                "draws_report",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("slug"),
        )
        op.create_index(
            op.f("ix_tax_worksheets_id"), "tax_worksheets", ["id"], unique=False
        )
    if "tax_lines" not in have:
        op.create_table(
            "tax_lines",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("worksheet_id", sa.Integer(), nullable=False),
            sa.Column("key", sa.String(length=10), nullable=False),
            sa.Column("code", sa.String(length=10), nullable=False),
            sa.Column("label", sa.String(length=120), nullable=False),
            sa.Column("kind", sa.String(length=10), nullable=False),
            sa.Column("position", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["worksheet_id"], ["tax_worksheets.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("worksheet_id", "key"),
        )
        op.create_index(op.f("ix_tax_lines_id"), "tax_lines", ["id"], unique=False)
    if "tax_line_assignments" not in have:
        op.create_table(
            "tax_line_assignments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("worksheet_id", sa.Integer(), nullable=False),
            sa.Column("account_id", sa.Integer(), nullable=False),
            sa.Column("line_key", sa.String(length=10), nullable=True),
            sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(
                ["worksheet_id"], ["tax_worksheets.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("worksheet_id", "account_id"),
        )
        op.create_index(
            op.f("ix_tax_line_assignments_id"),
            "tax_line_assignments",
            ["id"],
            unique=False,
        )


def downgrade() -> None:
    have = set(sa.inspect(op.get_bind()).get_table_names())
    for table in ("tax_line_assignments", "tax_lines", "tax_worksheets"):
        if table in have:
            op.drop_index(op.f(f"ix_{table}_id"), table_name=table)
            op.drop_table(table)
