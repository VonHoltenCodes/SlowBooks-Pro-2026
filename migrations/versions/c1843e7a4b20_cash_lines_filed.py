"""Mark the entries whose cash-basis lines a closed period was filed with (#1843)

The cash basis is worked out from the documents now, except on and before the
closing date, where each entry keeps the cash-basis lines it had. Entries in
the period that is closed today are marked here, before anything reads them
the new way: what is on file for them is what their reports showed. A book
with no closing date has none.

Revision ID: c1843e7a4b20
Revises: b1843d0c5a71
Create Date: 2026-12-27
"""

from datetime import date
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1843e7a4b20"
down_revision: Union[str, None] = "b1843d0c5a71"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# the entries whose cash lines the app wrote; as of this revision
SOURCES = (
    "payment",
    "payment_void",
    "payment_return",
    "payment_return_void",
    "payment_refund",
    "payment_refund_void",
    "bill_payment",
    "bill_payment_void",
    "credit_memo",
    "credit_memo_void",
    "credit_memo_refund",
    "credit_memo_refund_void",
    "vendor_credit",
    "vendor_credit_void",
)


def _closing_date(bind) -> date | None:
    value = bind.execute(
        sa.text("SELECT value FROM settings WHERE key = 'closing_date'")
    ).scalar()
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def upgrade() -> None:
    op.add_column(
        "transactions", sa.Column("cash_lines_filed", sa.Date(), nullable=True)
    )
    bind = op.get_bind()
    closing = _closing_date(bind)
    if closing is None:
        return
    entries = sa.table(
        "transactions",
        sa.column("id", sa.Integer),
        sa.column("date", sa.Date),
        sa.column("source_type", sa.String),
        sa.column("cash_lines_filed", sa.Date),
    )
    lines = sa.table(
        "transaction_lines",
        sa.column("transaction_id", sa.Integer),
        sa.column("basis", sa.String),
    )
    bind.execute(
        sa.update(entries)
        .where(
            entries.c.date <= closing,
            entries.c.source_type.in_(SOURCES),
            entries.c.id.in_(
                sa.select(lines.c.transaction_id).where(lines.c.basis == "cash")
            ),
        )
        .values(cash_lines_filed=closing)
    )


def downgrade() -> None:
    op.drop_column("transactions", "cash_lines_filed")
