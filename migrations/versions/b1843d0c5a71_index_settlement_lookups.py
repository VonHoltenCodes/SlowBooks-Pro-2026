"""Index what the settlement views look documents up by (#1843)

A view works out what each invoice, bill and credit still has open from the
payments and credits applied to it, one document at a time. The tables that
say what was applied to what had no index on either side, so each document
read the whole table.

Built as the indexes of a7c3e9f1b5d2 were: CONCURRENTLY on Postgres, outside
the migration transaction; a column that already leads an index is skipped;
an INVALID index an interrupted build left is dropped and rebuilt.

Revision ID: b1843d0c5a71
Revises: d4b91c7e1631
Create Date: 2026-12-26
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b1843d0c5a71"
down_revision: Union[str, None] = "d4b91c7e1631"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# table -> foreign-key columns to index
FK_INDEXES: dict[str, list[str]] = {
    "payment_allocations": ["payment_id", "invoice_id"],
    "credit_applications": ["credit_memo_id", "invoice_id"],
    "bill_payment_allocations": ["bill_payment_id", "bill_id"],
    "credit_memos": ["customer_id"],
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
