"""Attn on estimates and credit memos, and the name saved with the pick (#1231)

b1231f7a9c2e gave invoices (a sales receipt is one) and purchase orders a
``contact_id``, the contact the document is addressed to ("Attn:"). This
step gives estimates and credit memos the same nullable column, a foreign
key to contacts that clears itself when the contact row goes (ON DELETE SET
NULL), indexed as theirs are; and all four tables ``contact_name``, the
contact's name as it was when the pick was saved, so an issued document
prints the name it was issued with after the contact is renamed or its row
is gone. Every document from before this step names nobody and prints as it
did.

Idempotent (a database built by create_all already has the columns). Batch
mode adds the foreign key on SQLite and PostgreSQL alike; downgrade drops
what is there.

Revision ID: c2331b2a7c02
Revises: e1568d2f7a3c
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2331b2a7c02"
down_revision: Union[str, None] = "e1568d2f7a3c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# the tables that get contact_id here (invoices and purchase_orders have it)
NEW_PICK = ("estimates", "credit_memos")
# the tables that keep the name saved with the pick
SAVED_NAME = ("invoices", "estimates", "credit_memos", "purchase_orders")


def _fk(table: str) -> str:
    return f"fk_{table}_contact_id"


def _ix(table: str) -> str:
    return f"ix_{table}_contact_id"


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    existing = set(insp.get_table_names())
    for table in SAVED_NAME:
        if table not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        add_pick = table in NEW_PICK and "contact_id" not in have
        add_name = "contact_name" not in have
        if not (add_pick or add_name):
            continue
        with op.batch_alter_table(table) as batch:
            if add_pick:
                batch.add_column(sa.Column("contact_id", sa.Integer(), nullable=True))
                batch.create_foreign_key(
                    _fk(table), "contacts", ["contact_id"], ["id"], ondelete="SET NULL"
                )
                batch.create_index(_ix(table), ["contact_id"])
            if add_name:
                batch.add_column(
                    sa.Column("contact_name", sa.String(200), nullable=True)
                )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    existing = set(insp.get_table_names())
    for table in SAVED_NAME:
        if table not in existing:
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        drop_pick = table in NEW_PICK and "contact_id" in have
        drop_name = "contact_name" in have
        if not (drop_pick or drop_name):
            continue
        fks = {f["name"] for f in insp.get_foreign_keys(table)}
        indexes = {i["name"] for i in insp.get_indexes(table)}
        with op.batch_alter_table(table) as batch:
            if drop_pick:
                if _ix(table) in indexes:
                    batch.drop_index(_ix(table))
                if _fk(table) in fks:
                    batch.drop_constraint(_fk(table), type_="foreignkey")
                batch.drop_column("contact_id")
            if drop_name:
                batch.drop_column("contact_name")
