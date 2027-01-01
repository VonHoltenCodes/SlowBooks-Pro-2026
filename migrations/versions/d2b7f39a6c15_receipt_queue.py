"""Keep each receipt, its uploader and the result until attachment (#1952)."""

from alembic import op
import sqlalchemy as sa

revision = "d2b7f39a6c15"
down_revision = "c9246e1f7a30"
branch_labels = None
depends_on = None

COLUMNS = {
    "scan_owner": sa.String(255),
    "scan_state": sa.String(12),
    "scan_slot": sa.Integer(),
    "scan_result": sa.LargeBinary(),
}


def _existing():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("stored_files"):
        return None
    return {c["name"] for c in inspector.get_columns("stored_files")}


def upgrade():
    existing = _existing()
    if existing is not None:
        for name, kind in COLUMNS.items():
            if name not in existing:
                op.add_column("stored_files", sa.Column(name, kind, nullable=True))


def downgrade():
    existing = _existing()
    if existing is not None:
        for name in COLUMNS:
            if name in existing:
                op.drop_column("stored_files", name)
