"""Index the unindexed foreign keys on the large tables

Postgres does not index the referencing side of a foreign key. A catalog
scan of a live database found these columns on the biggest tables with no
index leading on them, so per-customer / per-vendor / per-job / per-bill
lookups and the ON DELETE checks scanned the whole table. Only tables with
real row counts are covered here; the small ones scan fast enough that an
index would only add write cost.

On Postgres each index is built CONCURRENTLY (no write lock) outside the
migration transaction. SQLite gets a plain CREATE INDEX. The upgrade is
idempotent: a column that already leads an index is skipped, and an INVALID
index left behind by an interrupted concurrent build is dropped and rebuilt.

Revision ID: a7c3e9f1b5d2
Revises: e1792a7c3b50
Create Date: 2026-12-25
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7c3e9f1b5d2"
down_revision: Union[str, None] = "e1792a7c3b50"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# table -> foreign-key columns to index
FK_INDEXES: dict[str, list[str]] = {
    "transaction_lines": [
        "job_id",
        "class_id",
        "cost_code_id",
        "reconciliation_id",
        "billed_invoice_line_id",
    ],
    "invoice_lines": ["job_id", "class_id", "cost_code_id", "item_id"],
    "transactions": ["job_id", "class_id"],
    "invoices": [
        "customer_id",
        "job_id",
        "class_id",
        "transaction_id",
        "pay_application_id",
    ],
    "bill_lines": [
        "bill_id",
        "account_id",
        "job_id",
        "class_id",
        "cost_code_id",
        "item_id",
        "billed_invoice_line_id",
        "purchase_order_line_id",
    ],
    "payments": [
        "customer_id",
        "deposit_to_account_id",
        "class_id",
        "transaction_id",
    ],
    "bills": ["job_id", "class_id", "po_id", "transaction_id"],
    "bill_payments": [
        "vendor_id",
        "pay_from_account_id",
        "class_id",
        "transaction_id",
    ],
}


def _name(table: str, column: str) -> str:
    return f"ix_{table}_{column}"


def _invalid_indexes(bind) -> set[str]:
    rows = bind.execute(
        sa.text(
            "SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
            "WHERE NOT i.indisvalid AND c.relnamespace = current_schema()::regnamespace"
        )
    )
    return {r[0] for r in rows}


def upgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    invalid = _invalid_indexes(bind) if pg else set()

    todo: list[tuple[str, str]] = []
    for table, columns in FK_INDEXES.items():
        if table not in tables:
            continue
        have_cols = {c["name"] for c in insp.get_columns(table)}
        indexes = insp.get_indexes(table)
        covered = {i["column_names"][0] for i in indexes if i["column_names"]}
        for col in columns:
            name = _name(table, col)
            if col not in have_cols:
                continue
            if name in invalid:
                todo.append((table, col))  # rebuild below
            elif col not in covered:
                todo.append((table, col))

    if not todo:
        return

    if pg:
        with op.get_context().autocommit_block():
            for table, col in todo:
                name = _name(table, col)
                if name in invalid:
                    op.execute(f'DROP INDEX CONCURRENTLY IF EXISTS "{name}"')
                op.create_index(
                    name,
                    table,
                    [col],
                    postgresql_concurrently=True,
                    if_not_exists=True,
                )
    else:
        for table, col in todo:
            op.create_index(_name(table, col), table, [col], if_not_exists=True)


def downgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())

    drops: list[tuple[str, str]] = []
    for table, columns in FK_INDEXES.items():
        if table not in tables:
            continue
        existing = {i["name"] for i in insp.get_indexes(table)}
        for col in columns:
            if _name(table, col) in existing:
                drops.append((table, col))

    if pg:
        with op.get_context().autocommit_block():
            for table, col in drops:
                op.drop_index(
                    _name(table, col),
                    table_name=table,
                    postgresql_concurrently=True,
                    if_exists=True,
                )
    else:
        for table, col in drops:
            op.drop_index(_name(table, col), table_name=table, if_exists=True)
