"""equipment on bill lines, and a unit's fixed asset (#1568)

- bill_lines.equipment_id — the piece of equipment a bill line's cost is
  for (a repair, fuel, a rental).
- transaction_lines.equipment_id — the same unit on the journal line the
  bill line posts, so the equipment report reads the ledger itself.
- equipment.fixed_asset_id — the fixed asset the unit is on the books as;
  its depreciation is a cost of the unit on the report.

Additive: every bill, journal line and unit already in the books keeps its
figures, with the new columns empty. Each column is made only when missing
(books built by create_all upgrade as a no-op). Downgrade drops them.

Revision ID: e1568d2f7a3c
Revises: c1570e4a8b2d
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e1568d2f7a3c"
down_revision: Union[str, None] = "c1570e4a8b2d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (table, column, the table its foreign key points at, indexed)
COLUMNS = (
    ("bill_lines", "equipment_id", "equipment", True),
    ("transaction_lines", "equipment_id", "equipment", True),
    ("equipment", "fixed_asset_id", "fixed_assets", False),
)


def _columns(insp, table) -> set | None:
    if table not in insp.get_table_names():
        return None
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, column, target, indexed in COLUMNS:
        have = _columns(insp, table)
        if have is None or column in have:
            continue
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column(column, sa.Integer(), nullable=True))
            batch.create_foreign_key(f"fk_{table}_{column}", target, [column], ["id"])
            if indexed:
                batch.create_index(f"ix_{table}_{column}", [column])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    for table, column, _target, indexed in reversed(COLUMNS):
        have = _columns(insp, table)
        if have is None or column not in have:
            continue
        index_names = {i["name"] for i in insp.get_indexes(table)}
        fk_names = {f["name"] for f in insp.get_foreign_keys(table)}
        with op.batch_alter_table(table) as batch:
            if indexed and f"ix_{table}_{column}" in index_names:
                batch.drop_index(f"ix_{table}_{column}")
            if f"fk_{table}_{column}" in fk_names:
                batch.drop_constraint(f"fk_{table}_{column}", type_="foreignkey")
            batch.drop_column(column)
