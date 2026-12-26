"""Index the employee and date range read in weekly review and save order."""

from alembic import op
import sqlalchemy as sa

revision = "1805a7e5c003"
down_revision = "1805a7e5c002"
branch_labels = None
depends_on = None

INDEX = "ix_time_entries_employee_date_id"


def upgrade():
    if not any(
        index["name"] == INDEX
        for index in sa.inspect(op.get_bind()).get_indexes("time_entries")
    ):
        op.create_index(INDEX, "time_entries", ["employee_id", "date", "id"])


def downgrade():
    op.drop_index(INDEX, table_name="time_entries")
