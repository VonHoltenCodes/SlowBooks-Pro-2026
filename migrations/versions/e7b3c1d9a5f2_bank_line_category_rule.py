"""bank_transactions.category_rule_id: the bank rule that set a line's category

A statement line on To Review kept a category but nothing said where it
came from, so a rule run could not tell a category a person picked from
one an earlier rule set: Apply Rules Now replaced picks made by hand, and
deleting or changing a rule left its categories behind (#1578). The line
now names the rule that set its category; a category picked by hand names
none.

One nullable column, a foreign key to bank_rules (ON DELETE SET NULL) and
its index. Every line already there starts with none, so its category is
treated as picked by hand and no rule run replaces it. Idempotent (a
database built by create_all already has the column). Batch mode adds the
foreign key on SQLite and PostgreSQL alike; downgrade drops what is there.

Revision ID: e7b3c1d9a5f2
Revises: d3a5f19c0e42
Create Date: 2026-12-16
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "e7b3c1d9a5f2"
down_revision: Union[str, None] = "d3a5f19c0e42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "bank_transactions"
COLUMN = "category_rule_id"
FK = "fk_bank_transactions_category_rule_id"
INDEX = "ix_bank_transactions_category_rule_id"


def _have(insp) -> set[str]:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    tables = set(insp.get_table_names())
    if TABLE not in tables:
        return
    if COLUMN not in _have(insp):
        with op.batch_alter_table(TABLE) as batch:
            batch.add_column(sa.Column(COLUMN, sa.Integer(), nullable=True))
            if "bank_rules" in tables:
                batch.create_foreign_key(
                    FK, "bank_rules", [COLUMN], ["id"], ondelete="SET NULL"
                )
        insp = sa.inspect(op.get_bind())
    if INDEX not in {i["name"] for i in insp.get_indexes(TABLE)}:
        op.create_index(INDEX, TABLE, [COLUMN])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names() or COLUMN not in _have(insp):
        return
    if INDEX in {i["name"] for i in insp.get_indexes(TABLE)}:
        op.drop_index(INDEX, table_name=TABLE)
    fks = {f["name"] for f in insp.get_foreign_keys(TABLE)}
    with op.batch_alter_table(TABLE) as batch:
        if FK in fks:
            batch.drop_constraint(FK, type_="foreignkey")
        batch.drop_column(COLUMN)
