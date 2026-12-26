"""Join the existing weekly timesheet and API pack revisions.

Both revisions have been used independently. Preserve their ancestry so
upgrading either database applies the other change exactly once.
"""

revision = "1805a7e5c002"
down_revision = ("e1792a7c3b50", "1805a7e5c001")
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass
