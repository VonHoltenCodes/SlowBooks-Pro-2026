"""an invoice can be kept off online payment (#1295)

An invoice paid some other way (a check, a transfer the customer's own
system makes) still got a public pay link and its token, and Copy Payment
Link or an email could put it in front of the customer. From here an
invoice, and a recurring invoice's schedule for the invoices it makes, can
say "no online payment": such an invoice has no pay token, and no pay link
is made for it. One boolean column on each table, false on every row there
is, so every invoice there is keeps the link it has.

Idempotent, table by table (a database built by create_all already has
them).

Revision ID: c1295b4d6e8a
Revises: c1128e5a7d0f
Create Date: 2026-12-04
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1295b4d6e8a"
down_revision: Union[str, None] = "c1128e5a7d0f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLUMN = "no_online_payment"
TABLES = ("invoices", "recurring_invoices")


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    names = insp.get_table_names()
    for table in TABLES:
        if table not in names:
            continue
        if COLUMN in {c["name"] for c in insp.get_columns(table)}:
            continue
        with op.batch_alter_table(table) as batch:
            batch.add_column(
                sa.Column(
                    COLUMN,
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    names = insp.get_table_names()
    for table in TABLES:
        if table not in names:
            continue
        if COLUMN not in {c["name"] for c in insp.get_columns(table)}:
            continue
        with op.batch_alter_table(table) as batch:
            batch.drop_column(COLUMN)
