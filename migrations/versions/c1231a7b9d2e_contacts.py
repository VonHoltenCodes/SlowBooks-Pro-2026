"""contacts: the people at a customer or a vendor (#1231)

A customer or vendor held one email and one phone; the buyer, the accounts
payable desk and the owner went into the notes. The contacts table holds
any number of people for each: a name, a title, an email, a phone and a
mobile, notes, a primary mark, and, for a customer's contact, which
documents the person is copied on when they are emailed (invoices and
estimates, statements, reminders). A contact made inactive is kept. The
customer's and the vendor's own email and phone are left as they are, and
no row is made for any of them.

Idempotent (a database built by create_all already has the table).

Revision ID: c1231a7b9d2e
Revises: c1295b4d6e8a
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c1231a7b9d2e"
down_revision: Union[str, None] = "c1295b4d6e8a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FLAGS = (
    "is_primary",
    "receives_invoices",
    "receives_statements",
    "receives_reminders",
)


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "contacts" in insp.get_table_names():
        return
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=True
        ),
        sa.Column(
            "vendor_id", sa.Integer(), sa.ForeignKey("vendors.id"), nullable=True
        ),
        sa.Column("first_name", sa.String(length=100), nullable=True),
        sa.Column("last_name", sa.String(length=100), nullable=True),
        sa.Column("title", sa.String(length=100), nullable=True),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("mobile", sa.String(length=50), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        *(
            sa.Column(flag, sa.Boolean(), nullable=False, server_default=sa.false())
            for flag in FLAGS
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=True,
        ),
        sa.CheckConstraint(
            "(customer_id IS NOT NULL AND vendor_id IS NULL) OR "
            "(customer_id IS NULL AND vendor_id IS NOT NULL)",
            name="ck_contacts_one_owner",
        ),
    )
    op.create_index("ix_contacts_id", "contacts", ["id"])
    op.create_index("ix_contacts_customer_id", "contacts", ["customer_id"])
    op.create_index("ix_contacts_vendor_id", "contacts", ["vendor_id"])


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if "contacts" not in insp.get_table_names():
        return
    op.drop_index("ix_contacts_vendor_id", table_name="contacts")
    op.drop_index("ix_contacts_customer_id", table_name="contacts")
    op.drop_index("ix_contacts_id", table_name="contacts")
    op.drop_table("contacts")
