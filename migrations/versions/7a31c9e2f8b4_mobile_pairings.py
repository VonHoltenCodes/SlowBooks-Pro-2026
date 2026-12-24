"""One-time mobile device pairing grants.

Revision ID: 7a31c9e2f8b4
Revises: d94b7c2e1755
"""

from alembic import op
import sqlalchemy as sa

revision = "7a31c9e2f8b4"
down_revision = "d94b7c2e1755"
branch_labels = None
depends_on = None


def upgrade():
    if "mobile_pairings" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "mobile_pairings",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("token_hash", sa.String(64), unique=True, nullable=False),
            sa.Column("device_name", sa.String(60), nullable=False),
            sa.Column("company_file", sa.String(512), nullable=False),
            sa.Column("origin", sa.String(512), nullable=False),
            sa.Column("restore_mark", sa.String(64), nullable=True),
            sa.Column("created_by", sa.String(100), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("consumed_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column(
                "token_id", sa.Integer(), sa.ForeignKey("api_tokens.id"), unique=True
            ),
        )


def downgrade():
    if "mobile_pairings" in sa.inspect(op.get_bind()).get_table_names():
        # Never leave valid device tokens behind after removing their registry.
        grants = sa.table("mobile_pairings", sa.column("token_id"))
        tokens = sa.table("api_tokens", sa.column("id"), sa.column("is_active"))
        op.execute(
            tokens.update()
            .where(tokens.c.id.in_(sa.select(grants.c.token_id)))
            .values(is_active=False)
        )
        op.drop_table("mobile_pairings")
