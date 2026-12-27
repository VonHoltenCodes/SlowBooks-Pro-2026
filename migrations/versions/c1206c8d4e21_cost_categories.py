"""cost categories: how a cost billed to a customer is grouped and posted (#1206)

``cost_categories`` is a short list a company keeps under Settings. It comes
with "Consultant services" and "Reimbursable expenses", both not in use, so
nothing changes until a company turns one on. An item and an account may
each name the category their costs start in; an invoice line keeps the
category it was saved under, with its name, its place and the accounts it
posts to. No stored line gets one: every invoice stays as it was.

Each step looks first at what is there (a database whose first tables were
made from today's models has them already). SQLite adds a column with its
REFERENCES clause in one ALTER TABLE, so no table is rebuilt.

Revision ID: c1206c8d4e21
Revises: d1288a5c0b31
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1206c8d4e21"
down_revision: Union[str, None] = "d1288a5c0b31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "cost_categories"
SEEDS = ("Consultant services", "Reimbursable expenses")
# table, column, the table it names
LINKS = (
    ("items", "cost_category_id", TABLE),
    ("accounts", "cost_category_id", TABLE),
    ("invoice_lines", "cost_category_id", TABLE),
    ("invoice_lines", "post_account_id", "accounts"),
    ("invoice_lines", "markup_account_id", "accounts"),
)
PLAIN = (
    ("cost_category_name", lambda: sa.Column("cost_category_name", sa.String(100))),
    ("cost_category_order", lambda: sa.Column("cost_category_order", sa.Integer())),
    (
        "is_category_markup",
        lambda: sa.Column(
            "is_category_markup",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    ),
)
INDEX = "ix_invoice_lines_cost_category_id"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _indexes(table: str) -> set[str]:
    return {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(table)}


def _sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def upgrade() -> None:
    if TABLE not in _tables():
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("name", sa.String(100), nullable=False, unique=True),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column(
                "markup_pct", sa.Numeric(7, 4), nullable=False, server_default="0"
            ),
            sa.Column(
                "markup_own_line",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            ),
            sa.Column(
                "markup_account_id",
                sa.Integer(),
                sa.ForeignKey("accounts.id"),
                nullable=True,
            ),
            sa.Column("posting", sa.String(20), nullable=False, server_default="item"),
            sa.Column(
                "income_account_id",
                sa.Integer(),
                sa.ForeignKey("accounts.id"),
                nullable=True,
            ),
            sa.Column(
                "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
            ),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.CheckConstraint(
                "posting IN ('item', 'cost_account', 'income_account')",
                name="ck_cost_categories_posting",
            ),
            sa.CheckConstraint("markup_pct >= 0", name="ck_cost_categories_markup_pct"),
        )
        op.create_index(f"ix_{TABLE}_id", TABLE, ["id"])

    for table, column, names in LINKS:
        if table not in _tables() or column in _columns(table):
            continue
        if _sqlite():
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN {column} INTEGER "
                f"REFERENCES {names} (id)"
            )
        else:
            op.add_column(table, sa.Column(column, sa.Integer(), nullable=True))
            op.create_foreign_key(
                f"fk_{table}_{column}", table, names, [column], ["id"]
            )
    if "invoice_lines" in _tables():
        have = _columns("invoice_lines")
        for name, column in PLAIN:
            if name not in have:
                op.add_column("invoice_lines", column())
        if INDEX not in _indexes("invoice_lines"):
            op.create_index(INDEX, "invoice_lines", ["cost_category_id"])

    bind = op.get_bind()
    if not bind.execute(sa.text(f"SELECT COUNT(*) FROM {TABLE}")).scalar():
        op.bulk_insert(
            sa.table(
                TABLE,
                sa.column("name", sa.String),
                sa.column("sort_order", sa.Integer),
                sa.column("is_active", sa.Boolean),
            ),
            [
                {"name": name, "sort_order": n, "is_active": False}
                for n, name in enumerate(SEEDS, start=1)
            ],
        )


def downgrade() -> None:
    tables = _tables()
    if "invoice_lines" in tables and INDEX in _indexes("invoice_lines"):
        op.drop_index(INDEX, table_name="invoice_lines")
    going: dict[str, list[str]] = {}
    for table, column, _names in LINKS:
        going.setdefault(table, []).append(column)
    going["invoice_lines"] += [name for name, _column in PLAIN]
    for table, columns in going.items():
        if table not in tables:
            continue
        columns = [c for c in columns if c in _columns(table)]
        if not columns:
            continue
        if _sqlite():
            # a column with a REFERENCES clause needs the table rebuilt
            with op.batch_alter_table(table) as batch:
                for column in columns:
                    batch.drop_column(column)
        else:
            for column in columns:
                op.drop_column(table, column)
    if TABLE in tables:
        op.drop_table(TABLE)
