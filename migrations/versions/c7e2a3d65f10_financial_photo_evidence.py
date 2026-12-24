"""Keep financial photo provenance and prevent deleting its stored bytes."""

from alembic import op
import sqlalchemy as sa

revision = "c7e2a3d65f10"
down_revision = "b83e5d2c1729"
branch_labels = None
depends_on = None


def upgrade():
    if not sa.inspect(op.get_bind()).has_table("audit_evidence"):
        op.create_table(
            "audit_evidence",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "stored_file_id",
                sa.Integer(),
                sa.ForeignKey("stored_files.id", ondelete="RESTRICT"),
                nullable=False,
                unique=True,
            ),
            sa.Column("attachment_id", sa.Integer(), nullable=False),
            sa.Column("entity_type", sa.String(50), nullable=False),
            sa.Column("entity_id", sa.Integer(), nullable=False),
            sa.Column("filename", sa.String(255), nullable=False),
            sa.Column("mime_type", sa.String(100), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("size", sa.Integer(), nullable=False),
            sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "recorded_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column("actor", sa.String(255), nullable=False),
            sqlite_autoincrement=True,
        )


def downgrade():
    # Do not silently discard evidence provenance when rolling back.
    if sa.inspect(op.get_bind()).has_table("audit_evidence"):
        if (
            op.get_bind()
            .execute(sa.text("SELECT COUNT(*) FROM audit_evidence"))
            .scalar()
        ):
            raise RuntimeError("Cannot downgrade with retained audit evidence.")
        op.drop_table("audit_evidence")
