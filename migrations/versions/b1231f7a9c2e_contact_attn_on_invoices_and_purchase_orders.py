"""invoices and purchase_orders: the contact a document is addressed to (#1231)

An invoice or purchase order can pick one of its customer's or vendor's
contacts as "Attn:", printed on the PDF. The column is nullable and
references contacts; a contact stays on the document when it is made
inactive. Idempotent, so a database made by create_all() already holding
the columns upgrades cleanly. downgrade drops the columns and their indexes.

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

TABLES = ("invoices", "purchase_orders")
INDEXES = {
    "invoices": "ix_invoices_contact_id",
    "purchase_orders": "ix_purchase_orders_contact_id",
}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    for table in TABLES:
        if table not in tables:
            continue
        present = {c["name"] for c in insp.get_columns(table)}
        if "contact_id" not in present:
            op.add_column(
                table,
                sa.Column(
                    "contact_id",
                    sa.Integer(),
                    sa.ForeignKey("contacts.id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
        index = INDEXES[table]
        if index not in {i["name"] for i in insp.get_indexes(table)}:
            op.create_index(index, table, ["contact_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    for table in TABLES:
        if table not in tables:
            continue
        index = INDEXES[table]
        if index in {i["name"] for i in insp.get_indexes(table)}:
            op.drop_index(index, table_name=table)
        present = {c["name"] for c in insp.get_columns(table)}
        if "contact_id" in present:
            with op.batch_alter_table(table) as batch:
                batch.drop_column("contact_id")
