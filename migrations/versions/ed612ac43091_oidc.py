"""Bind external users to the issuer and subject in their company."""

import sqlalchemy as sa
from alembic import op

revision = "ed612ac43091"
down_revision = "b1504a7c3e91"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("users"):
        return
    existing = {c["name"] for c in inspector.get_columns("users")}
    for col in (
        sa.Column("auth_source", sa.String(10), nullable=False, server_default="local"),
        sa.Column("oidc_issuer", sa.String(512)),
        sa.Column("oidc_subject", sa.String(255)),
    ):
        if col.name not in existing:
            op.add_column("users", col)
    if not any(i["name"] == "uq_users_oidc" for i in inspector.get_indexes("users")):
        op.create_index(
            "uq_users_oidc", "users", ["oidc_issuer", "oidc_subject"], unique=True
        )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT count(*) FROM users WHERE auth_source='oidc'")
    ):
        raise RuntimeError("Cannot discard external identity bindings")
    op.drop_index("uq_users_oidc", table_name="users")
    for name in ("oidc_subject", "oidc_issuer", "auth_source"):
        op.drop_column("users", name)
