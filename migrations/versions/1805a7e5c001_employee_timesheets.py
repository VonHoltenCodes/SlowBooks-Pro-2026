"""Native customer/work-type time tracking and employee portal workflow.

Revision ID: 1805a7e5c001
Revises: c1099e5a7b301
"""

from alembic import op
import sqlalchemy as sa

revision = "1805a7e5c001"
down_revision = "c1099e5a7b301"
branch_labels = None
depends_on = None


def upgrade():
    # Fresh installs create the current model before Alembic runs.
    existing = {
        c["name"] for c in sa.inspect(op.get_bind()).get_columns("time_entries")
    }
    with op.batch_alter_table("time_entries") as batch:
        for name, target in (("customer_id", "customers"), ("work_type_id", "items")):
            if name not in existing:
                batch.add_column(sa.Column(name, sa.Integer(), nullable=True))
                batch.create_foreign_key(
                    f"fk_time_entries_{name}", target, [name], ["id"]
                )
                batch.create_index(f"ix_time_entries_{name}", [name])
        for name in ("billable", "portal_entered"):
            if name not in existing:
                batch.add_column(
                    sa.Column(
                        name, sa.Boolean(), nullable=False, server_default=sa.false()
                    )
                )
        if "return_reason" not in existing:
            batch.add_column(sa.Column("return_reason", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table(
        "time_entries", naming_convention={"fk": "fk_%(table_name)s_%(column_0_name)s"}
    ) as batch:
        for name in ("customer_id", "work_type_id"):
            batch.drop_index(f"ix_time_entries_{name}")
            batch.drop_constraint(f"fk_time_entries_{name}", type_="foreignkey")
            batch.drop_column(name)
        for name in ("billable", "portal_entered", "return_reason"):
            batch.drop_column(name)
