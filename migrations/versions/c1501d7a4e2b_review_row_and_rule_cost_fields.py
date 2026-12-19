"""cost code and cost type on the To review row's picks and on a bank rule (#1501)

A bank entry on a job can carry a cost code and a cost type of its own
(#1501), so the job's Cost Detail reads it under the type and code chosen.
The To review row kept the category, class, job, name and memo picked for a
line (#904, #1049), and a bank rule the job it puts a matched line on
(#675), but neither could hold a cost code or a cost type: from the feed a
line had to be added and then edited. Now:

1. bank_transactions.pick_cost_code_id and pick_cost_type: the cost code and
   cost type picked on the row, kept until the line is added. Plain ids, no
   foreign key, as the row's other picks: a pick never stops a record's
   delete, and one whose record is gone is passed over.
2. bank_rules.cost_code_id (FK cost_codes) and bank_rules.cost_type: the
   cost code and cost type a rule gives the line it puts on its job.

Every column is nullable: a line or a rule from before this step has none,
and reads and posts exactly as it did. Idempotent, column by column (a
database built by create_all already has them). Batch mode adds the foreign
key on SQLite and PostgreSQL alike; downgrade drops what is there.

Revision ID: c1501d7a4e2b
Revises: 7e2a47052486
Create Date: 2026-12-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1501d7a4e2b"
down_revision: Union[str, None] = "7e2a47052486"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LINES = "bank_transactions"
RULES = "bank_rules"
# the row's picks: (column, type)
PICKS = (
    ("pick_cost_code_id", sa.Integer),
    ("pick_cost_type", lambda: sa.String(20)),
)
FK = "fk_bank_rules_cost_code_id"


def _have(insp, table: str) -> set[str]:
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    if LINES in tables:
        have = _have(insp, LINES)
        missing = [(name, kind) for name, kind in PICKS if name not in have]
        if missing:
            with op.batch_alter_table(LINES) as batch:
                for name, kind in missing:
                    batch.add_column(sa.Column(name, kind(), nullable=True))
    if RULES in tables:
        have = _have(insp, RULES)
        if not {"cost_code_id", "cost_type"} <= have:
            with op.batch_alter_table(RULES) as batch:
                if "cost_code_id" not in have:
                    batch.add_column(
                        sa.Column("cost_code_id", sa.Integer(), nullable=True)
                    )
                    batch.create_foreign_key(FK, "cost_codes", ["cost_code_id"], ["id"])
                if "cost_type" not in have:
                    batch.add_column(
                        sa.Column("cost_type", sa.String(20), nullable=True)
                    )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    if RULES in tables:
        have = _have(insp, RULES)
        if {"cost_code_id", "cost_type"} & have:
            fks = {f["name"] for f in insp.get_foreign_keys(RULES)}
            with op.batch_alter_table(RULES) as batch:
                if "cost_code_id" in have:
                    if FK in fks:
                        batch.drop_constraint(FK, type_="foreignkey")
                    batch.drop_column("cost_code_id")
                if "cost_type" in have:
                    batch.drop_column("cost_type")
    if LINES in tables:
        have = _have(insp, LINES)
        present = [name for name, _ in PICKS if name in have]
        if present:
            with op.batch_alter_table(LINES) as batch:
                for name in present:
                    batch.drop_column(name)
