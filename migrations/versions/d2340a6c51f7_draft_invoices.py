"""A draft invoice is not in the books; the ones there are become Open

Until 2.34.0 every invoice posted when it was saved, and "Draft" on one only
meant that it had not been marked sent. A draft is now an invoice that is
not posted. So the invoices saved as DRAFT, which are all in the books, get
the new status OPEN: posted, not marked sent. Only the word changes. No
amount, no entry and no ledger line is touched, in an open period or a
closed one, and the row's updated_at stays as it was.

PostgreSQL keeps the status in a native enum type (invoicestatus), so OPEN is
added to it. SQLite stores the name as text with no constraint.

An older backup comes through here when it is restored, so its drafts are
read the same way.

A downgrade turns OPEN back to DRAFT. The older build reads a DRAFT invoice
as posted, so it is refused while an unposted draft is on file: that build
would count it as owed. Post or delete the drafts first.

Revision ID: d2340a6c51f7
Revises: c1206c8d4e21
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d2340a6c51f7"
down_revision: Union[str, None] = "c1206c8d4e21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # a new value cannot be used in the transaction that adds it
        with op.get_context().autocommit_block():
            op.execute("ALTER TYPE invoicestatus ADD VALUE IF NOT EXISTS 'OPEN'")
    op.execute("UPDATE invoices SET status = 'OPEN' WHERE status = 'DRAFT'")


def downgrade() -> None:
    drafts = (
        op.get_bind()
        .execute(sa.text("SELECT COUNT(*) FROM invoices WHERE status = 'DRAFT'"))
        .scalar()
    )
    if drafts:
        raise RuntimeError(
            f"{drafts} draft invoice(s) are not in the books. The older version "
            "would read them as posted. Post or delete them before going back."
        )
    op.execute("UPDATE invoices SET status = 'DRAFT' WHERE status = 'OPEN'")
