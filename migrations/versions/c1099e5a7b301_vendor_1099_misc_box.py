"""Add vendor_1099_misc_box to vendors.

Adds a nullable ``vendor_1099_misc_box`` String(2) column to ``vendors``
for a MISC vendor's box on Form 1099-MISC (blank means Box 1 Rents).
The downgrade drops the column.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

revision: str = "c1099e5a7b301"
down_revision: Union[str, None] = "e1792a7c3b50"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = inspector.get_table_names()
    if "vendors" in table_names:
        column_names = {column["name"] for column in inspector.get_columns("vendors")}
        if "vendor_1099_misc_box" not in column_names:
            op.add_column(
                "vendors",
                sa.Column("vendor_1099_misc_box", sa.String(2), nullable=True),
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = inspector.get_table_names()
    if "vendors" in table_names:
        column_names = {column["name"] for column in inspector.get_columns("vendors")}
        if "vendor_1099_misc_box" in column_names:
            with op.batch_alter_table("vendors") as batch:
                batch.drop_column("vendor_1099_misc_box")
