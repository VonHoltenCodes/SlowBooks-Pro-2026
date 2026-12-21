"""invoices and purchase_orders: the contact a document is addressed to (#1231)

An invoice or purchase order can pick one of its customer's or vendor's
contacts as "Attn:", printed on the PDF. The column is nullable and
references contacts; a contact stays on the document when it is made
inactive. Idempotent, so a database made by create_all() already holding
the columns upgrades cleanly. Batch mode adds the foreign keys on SQLite
and PostgreSQL alike; downgrade drops what is there.

Revision ID: b1231f7a9c2e
Revises: a1569c3e7d2b
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b1231f7a9c2e"
down_revision: Union[str, None] = "a1569c3e7d2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = (
    ("invoices", "fk_invoices_contact_id", "ix_invoices_contact_id"),
    (
        "purchase_orders",
        "fk_purchase_orders_contact_id",
        "ix_purchase_orders_contact_id",
    ),
)


def _have(insp, table: str) -> set[str]:
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    for table, fk, index in TABLES:
        if table not in tables or "contact_id" in _have(insp, table):
            continue
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("contact_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                fk, "contacts", ["contact_id"], ["id"], ondelete="SET NULL"
            )
            batch.create_index(index, ["contact_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    for table, fk, index in TABLES:
        if table not in tables or "contact_id" not in _have(insp, table):
            continue
        fks = {f["name"] for f in insp.get_foreign_keys(table)}
        indexes = {i["name"] for i in insp.get_indexes(table)}
        with op.batch_alter_table(table) as batch:
            if index in indexes:
                batch.drop_index(index)
            if fk in fks:
                batch.drop_constraint(fk, type_="foreignkey")
            batch.drop_column("contact_id")
