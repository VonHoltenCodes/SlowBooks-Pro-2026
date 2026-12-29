"""A bank feed's statements and check images

What a feed brings besides transactions: a row for each statement PDF and
each check or deposit image it lists, with the stored file that holds the
bytes once they are brought. Both tables start empty.

Revision ID: d1b4f7e2a9c6
Revises: d1692a5c3e70
Create Date: 2026-12-27
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d1b4f7e2a9c6"
down_revision: Union[str, None] = "d1692a5c3e70"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _kept(table: str) -> list:
    return [
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("feed", sa.String(20), nullable=False),
        sa.Column("external_id", sa.String(100), nullable=False),
        sa.Column("external_account_id", sa.String(100), nullable=False),
        sa.Column("content_type", sa.String(40), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("sealed_sha256", sa.Text(), nullable=True),
        sa.Column("refused", sa.String(200), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
        sa.Column(
            "bank_account_id",
            sa.Integer(),
            sa.ForeignKey("bank_accounts.id", name=f"fk_{table}_bank_account"),
            nullable=True,
        ),
        sa.Column(
            "stored_file_id",
            sa.Integer(),
            sa.ForeignKey("stored_files.id", name=f"fk_{table}_stored_file"),
            nullable=True,
        ),
        sa.UniqueConstraint("feed", "external_id", name=f"uq_{table}_ext"),
    ]


def upgrade() -> None:
    op.create_table(
        "bank_feed_statements",
        *_kept("bank_feed_statements"),
        sa.Column("statement_date", sa.Date(), nullable=True),
    )
    op.create_index(
        "ix_bank_feed_statements_bank_account_id",
        "bank_feed_statements",
        ["bank_account_id"],
    )
    op.create_table(
        "bank_feed_check_images",
        *_kept("bank_feed_check_images"),
        sa.Column("check_number", sa.String(50), nullable=True),
        sa.Column("amount", sa.Numeric(15, 2), nullable=True),
        sa.Column("payee", sa.String(200), nullable=True),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=True),
        sa.Column("ocr_payee", sa.String(200), nullable=True),
        sa.Column("ocr_amount", sa.Numeric(15, 2), nullable=True),
        sa.Column("ocr_check_number", sa.String(50), nullable=True),
        sa.Column("ocr_bank_name", sa.String(200), nullable=True),
        sa.Column("ocr_check_date", sa.Date(), nullable=True),
        sa.Column("external_transaction_id", sa.String(100), nullable=True),
        sa.Column("bank_transaction_id", sa.Integer(), nullable=True),
    )
    for column in ("bank_account_id", "external_transaction_id", "bank_transaction_id"):
        op.create_index(
            f"ix_bank_feed_check_images_{column}", "bank_feed_check_images", [column]
        )


def downgrade() -> None:
    # The files go with the rows that name them: nothing else reads them.
    for column in ("bank_account_id", "external_transaction_id", "bank_transaction_id"):
        op.drop_index(
            f"ix_bank_feed_check_images_{column}", table_name="bank_feed_check_images"
        )
    op.drop_table("bank_feed_check_images")
    op.drop_index(
        "ix_bank_feed_statements_bank_account_id", table_name="bank_feed_statements"
    )
    op.drop_table("bank_feed_statements")
    op.get_bind().execute(
        sa.text(
            "DELETE FROM stored_files WHERE kind IN ('bank_statement', 'check_image')"
        )
    )
