"""Attention: the contact a document is addressed to (#1231)

An invoice (a sales receipt is one), an estimate, a credit memo and a
purchase order may name one of its customer's (or vendor's) contacts, and
print "Attn: <name>" at the top of the address block. Each table gets two
nullable columns: attn_contact_id, a foreign key to contacts that clears
itself when the contact row goes (ON DELETE SET NULL), and attn_name, the
contact's name as it was when it was picked, which stays. Every document
from before this step names nobody and prints as it did.

Idempotent (a database built by create_all already has the columns). Batch
mode adds the foreign key on SQLite and PostgreSQL alike; downgrade drops
what is there.

Revision ID: c2331b2a7c02
Revises: c2331a1e5f01
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2331b2a7c02"
down_revision: Union[str, None] = "c2331a1e5f01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("invoices", "estimates", "credit_memos", "purchase_orders")


def _fk(table: str) -> str:
    return f"fk_{table}_attn_contact_id"


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    existing = set(insp.get_table_names())
    for table in TABLES:
        if table not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        if "attn_contact_id" in have and "attn_name" in have:
            continue
        with op.batch_alter_table(table) as batch:
            if "attn_contact_id" not in have:
                batch.add_column(
                    sa.Column("attn_contact_id", sa.Integer(), nullable=True)
                )
                batch.create_foreign_key(
                    _fk(table),
                    "contacts",
                    ["attn_contact_id"],
                    ["id"],
                    ondelete="SET NULL",
                )
            if "attn_name" not in have:
                batch.add_column(sa.Column("attn_name", sa.String(200), nullable=True))


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    existing = set(insp.get_table_names())
    for table in TABLES:
        if table not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        if not {"attn_contact_id", "attn_name"} & have:
            continue
        fks = {f["name"] for f in insp.get_foreign_keys(table)}
        with op.batch_alter_table(table) as batch:
            if _fk(table) in fks:
                batch.drop_constraint(_fk(table), type_="foreignkey")
            for col in ("attn_contact_id", "attn_name"):
                if col in have:
                    batch.drop_column(col)
