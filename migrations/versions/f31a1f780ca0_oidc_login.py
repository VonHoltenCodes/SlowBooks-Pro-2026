"""Single-use OIDC redirects across workers."""

from alembic import op
import sqlalchemy as sa

revision = "f31a1f780ca0"
down_revision = "ed612ac43091"


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("oidc_logins"):
        op.create_table(
            "oidc_logins",
            sa.Column("digest", sa.String(64), primary_key=True),
            sa.Column("expires", sa.Integer(), nullable=False),
        )


def downgrade():
    op.drop_table("oidc_logins")
