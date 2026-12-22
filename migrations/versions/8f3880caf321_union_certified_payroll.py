"""union payroll, piece 5: certified payroll and prevailing wage (#1654)

- union_locals.kind — "union" (every local that exists today) or
  "prevailing_wage" (a wage determination entered as a rate sheet).
- certified_payroll_jobs — a job marked "certified payroll required", with
  the project's facts, the first week-ending date and the determination.
- certified_payroll_reports — one week's report as saved: its number, the
  Statement of Compliance and the digest of what was last printed.
- certified_payroll_classes — an employee's classification on a job typed
  on the report, and the determination classification a union employee is
  compared with.
- prevailing_plan_credits — what the company already pays per hour toward
  plans for an employee, which reduces the cash in lieu of fringes.
- pay_stub_certified_entries — each time entry as a pay stub paid it.

Additive: nothing that exists today changes (every local reads "union").
Each table and column is made only when missing (books built by create_all
upgrade as a no-op). Downgrade drops them.

Revision ID: 8f3880caf321
Revises: e4b7c2a9d130
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "8f3880caf321"
down_revision: Union[str, None] = "e4b7c2a9d130"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = (
    "pay_stub_certified_entries",
    "prevailing_plan_credits",
    "certified_payroll_classes",
    "certified_payroll_reports",
    "certified_payroll_jobs",
)


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _stamps():
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=True,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=True,
        ),
    ]


def upgrade() -> None:
    existing = _tables()
    if "union_locals" in existing and "kind" not in _columns("union_locals"):
        with op.batch_alter_table("union_locals") as batch:
            batch.add_column(
                sa.Column(
                    "kind",
                    sa.String(length=20),
                    nullable=False,
                    server_default="union",
                )
            )
    if "certified_payroll_jobs" not in existing:
        op.create_table(
            "certified_payroll_jobs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("job_id", sa.Integer(), nullable=False),
            sa.Column("required", sa.Boolean(), nullable=False),
            sa.Column("project_name", sa.String(length=200), nullable=True),
            sa.Column("project_location", sa.Text(), nullable=True),
            sa.Column("project_number", sa.String(length=100), nullable=True),
            sa.Column("awarding_party", sa.String(length=200), nullable=True),
            sa.Column("role", sa.String(length=8), nullable=False),
            sa.Column("first_week_ending", sa.Date(), nullable=False),
            sa.Column("determination_local_id", sa.Integer(), nullable=True),
            sa.Column("signer_name", sa.String(length=120), nullable=True),
            sa.Column("signer_title", sa.String(length=120), nullable=True),
            *_stamps(),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["determination_local_id"], ["union_locals.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_certified_payroll_jobs_id", "certified_payroll_jobs", ["id"]
        )
        op.create_index(
            "ix_certified_payroll_jobs_job_id",
            "certified_payroll_jobs",
            ["job_id"],
            unique=True,
        )
    if "certified_payroll_reports" not in existing:
        op.create_table(
            "certified_payroll_reports",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("job_id", sa.Integer(), nullable=False),
            sa.Column("week_ending", sa.Date(), nullable=False),
            sa.Column("payroll_number", sa.Integer(), nullable=False),
            sa.Column("signer_name", sa.String(length=120), nullable=True),
            sa.Column("signer_title", sa.String(length=120), nullable=True),
            sa.Column("fringe_choice", sa.String(length=12), nullable=False),
            sa.Column("exceptions_json", sa.Text(), nullable=True),
            sa.Column("remarks", sa.Text(), nullable=True),
            sa.Column("printed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("printed_digest", sa.String(length=64), nullable=True),
            *_stamps(),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "job_id", "week_ending", name="uq_certified_payroll_week"
            ),
        )
        op.create_index(
            "ix_certified_payroll_reports_id", "certified_payroll_reports", ["id"]
        )
        op.create_index(
            "ix_certified_payroll_reports_job_id",
            "certified_payroll_reports",
            ["job_id"],
        )
    if "certified_payroll_classes" not in existing:
        op.create_table(
            "certified_payroll_classes",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("employee_id", sa.Integer(), nullable=False),
            sa.Column("job_id", sa.Integer(), nullable=False),
            sa.Column("classification", sa.String(length=120), nullable=True),
            sa.Column("determination_classification_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(
                ["employee_id"], ["employees.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(
                ["determination_classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "employee_id", "job_id", name="uq_certified_payroll_class"
            ),
        )
        op.create_index(
            "ix_certified_payroll_classes_id", "certified_payroll_classes", ["id"]
        )
        op.create_index(
            "ix_certified_payroll_classes_employee_id",
            "certified_payroll_classes",
            ["employee_id"],
        )
    if "prevailing_plan_credits" not in existing:
        op.create_table(
            "prevailing_plan_credits",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("employee_id", sa.Integer(), nullable=False),
            sa.Column("hourly_credit", sa.Numeric(12, 4), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(
                ["employee_id"], ["employees.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_prevailing_plan_credits_id", "prevailing_plan_credits", ["id"]
        )
        op.create_index(
            "ix_prevailing_plan_credits_employee_id",
            "prevailing_plan_credits",
            ["employee_id"],
            unique=True,
        )
    if "pay_stub_certified_entries" not in existing:
        op.create_table(
            "pay_stub_certified_entries",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("time_entry_id", sa.Integer(), nullable=True),
            sa.Column("job_id", sa.Integer(), nullable=True),
            sa.Column("work_date", sa.Date(), nullable=False),
            sa.Column("kind", sa.String(length=12), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=True),
            sa.Column("local_name", sa.String(length=120), nullable=True),
            sa.Column("sheet_id", sa.Integer(), nullable=True),
            sa.Column("sheet_label", sa.String(length=120), nullable=True),
            sa.Column("classification_id", sa.Integer(), nullable=True),
            sa.Column("classification_name", sa.String(length=120), nullable=True),
            sa.Column("fund_classification_id", sa.Integer(), nullable=True),
            sa.Column("second_wage", sa.Boolean(), nullable=False),
            sa.Column("hours_regular", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_overtime", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_doubletime", sa.Numeric(10, 2), nullable=False),
            sa.Column("rate", sa.Numeric(12, 4), nullable=False),
            sa.Column("own_rate", sa.Numeric(12, 4), nullable=True),
            sa.Column("determination_wage", sa.Numeric(12, 4), nullable=True),
            sa.Column("fringe_rate", sa.Numeric(12, 4), nullable=True),
            sa.Column("plan_credit", sa.Numeric(12, 4), nullable=True),
            sa.Column("cash_fringe_rate", sa.Numeric(12, 4), nullable=True),
            sa.Column("premium_rate", sa.Numeric(12, 4), nullable=True),
            sa.Column("premium_names", sa.String(length=200), nullable=True),
            sa.Column("minimum_hours", sa.Numeric(10, 2), nullable=True),
            sa.Column("allowance_taxable", sa.Numeric(12, 2), nullable=True),
            sa.Column("allowance_other", sa.Numeric(12, 2), nullable=True),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["time_entry_id"], ["time_entries.id"], ondelete="SET NULL"
            ),
            sa.ForeignKeyConstraint(["job_id"], ["jobs.id"]),
            sa.ForeignKeyConstraint(["local_id"], ["union_locals.id"]),
            sa.ForeignKeyConstraint(["sheet_id"], ["union_rate_sheets.id"]),
            sa.ForeignKeyConstraint(
                ["classification_id"], ["union_classifications.id"]
            ),
            sa.ForeignKeyConstraint(
                ["fund_classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        for col in ("id", "pay_stub_id", "time_entry_id", "job_id"):
            op.create_index(
                f"ix_pay_stub_certified_entries_{col}",
                "pay_stub_certified_entries",
                [col],
            )


def downgrade() -> None:
    existing = _tables()
    for table in TABLES:
        if table in existing:
            op.drop_table(table)
    if "union_locals" in existing and "kind" in _columns("union_locals"):
        with op.batch_alter_table("union_locals") as batch:
            batch.drop_column("kind")
