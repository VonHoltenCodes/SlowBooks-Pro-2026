"""document tax rates are NOT NULL, with a server default of 0 (#1366)

Every document that carries a tax rate kept it in a nullable Numeric(7, 6)
column with only an app-side default of 0. The app always writes a number,
but a row written to the database by something else (a hand-made SQL
insert, another tool) could leave it NULL, and one such bill took the whole
Bills list down. 2.32.3 reads an empty rate as 0; this makes the database
agree:

1. Every NULL tax_rate on the seven tables becomes 0 (no tax), which is
   what the app has read it as since 2.32.3. Nothing else on the row moves.
2. The column becomes NOT NULL with a server default of 0, so an insert
   that leaves it out stores 0 and one that names NULL is refused.

The type stays Numeric(7, 6) (d3d40d716684). PostgreSQL alters each column
in place; SQLite rewrites the table (batch_alter_table), as d3d40d716684
does for the same seven tables. A table already NOT NULL with its default
(a database built by create_all) is left as it is.

The downgrade makes the columns nullable again with no server default. The
rows the upgrade filled keep their 0: which ones were empty is not known
any more, and 0 is what they read as either way.

Revision ID: 7e2a47052486
Revises: b1351d4e7a2c
Create Date: 2026-12-10
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "7e2a47052486"
down_revision: Union[str, None] = "b1351d4e7a2c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Every document that carries a tax rate (as d3d40d716684). Sales receipts
# are invoices.
TABLES = (
    "invoices",
    "estimates",
    "credit_memos",
    "recurring_invoices",
    "bills",
    "purchase_orders",
    "vendor_credits",
)
RATE = sa.Numeric(7, 6)


def _rate_column(insp, table: str) -> dict | None:
    for column in insp.get_columns(table):
        if column["name"] == "tax_rate":
            return column
    return None


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    present = set(insp.get_table_names())
    for table in TABLES:
        if table not in present:
            continue
        column = _rate_column(insp, table)
        if column is None:
            continue
        bind.execute(sa.text(f"UPDATE {table} SET tax_rate = 0 WHERE tax_rate IS NULL"))
        if not column["nullable"] and column.get("default") is not None:
            continue
        with op.batch_alter_table(table) as batch:
            batch.alter_column(
                "tax_rate",
                existing_type=RATE,
                nullable=False,
                server_default="0",
            )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    present = set(insp.get_table_names())
    for table in TABLES:
        if table not in present:
            continue
        column = _rate_column(insp, table)
        if column is None:
            continue
        if column["nullable"] and column.get("default") is None:
            continue
        with op.batch_alter_table(table) as batch:
            batch.alter_column(
                "tax_rate",
                existing_type=RATE,
                nullable=True,
                server_default=None,
            )
