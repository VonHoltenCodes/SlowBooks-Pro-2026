"""emailed pay stubs (#1950): employees.stub_password_mode and
employees.stub_password_enc, and the tables pay_stub_emails and
pay_stub_email_schedules

A processed pay run's stubs can be emailed to the employees as locked PDFs.
The password is formed by the company-wide rule unless the employee's record
says it has one of its own: stub_password_mode is "default" for every
employee that exists today, and stub_password_enc (that password, encrypted
with the payroll key the way a full Social Security number is) starts empty.
pay_stub_emails holds one row per stub that was sent, failed or was skipped,
claimed under a unique pay_stub_id so a stub is never emailed twice by
accident; pay_stub_email_schedules holds the day a run's stubs are to go.
Neither table holds a password, a Social Security digit or a pay figure.

Made only when missing (books built by create_all upgrade as a no-op).
Downgrade drops the two tables and the two columns, and with them every
per-employee pay stub password and the record of what was sent; the emails
log and the audit log keep their own rows.

Revision ID: 59cd1aaabaad
Revises: b2010a5e7c31
Create Date: 2027-01-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "59cd1aaabaad"
down_revision: Union[str, None] = "b2010a5e7c31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_EMAILS = "pay_stub_emails"
_SCHEDULES = "pay_stub_email_schedules"


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set[str]:
    insp = sa.inspect(op.get_bind())
    if table not in insp.get_table_names():
        return set()
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    present = _columns("employees")
    if present:
        if "stub_password_mode" not in present:
            op.add_column(
                "employees",
                sa.Column(
                    "stub_password_mode",
                    sa.String(length=10),
                    nullable=False,
                    server_default="default",
                ),
            )
        if "stub_password_enc" not in present:
            op.add_column(
                "employees", sa.Column("stub_password_enc", sa.Text(), nullable=True)
            )

    tables = _tables()
    if _EMAILS not in tables:
        op.create_table(
            _EMAILS,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_run_id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("employee_id", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column(
                "recipient", sa.String(length=254), nullable=False, server_default=""
            ),
            sa.Column("password_rule", sa.String(length=10), nullable=True),
            sa.Column("trigger", sa.String(length=20), nullable=False),
            sa.Column("email_log_id", sa.Integer(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("sent_by", sa.String(length=100), nullable=True),
            sa.Column(
                "sent_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=True,
            ),
            sa.ForeignKeyConstraint(
                ["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["employee_id"], ["employees.id"]),
            sa.ForeignKeyConstraint(["email_log_id"], ["email_log.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("pay_stub_id"),
        )
        op.create_index("ix_pay_stub_emails_id", _EMAILS, ["id"])
        op.create_index("ix_pay_stub_emails_pay_run_id", _EMAILS, ["pay_run_id"])
        op.create_index("ix_pay_stub_emails_employee_id", _EMAILS, ["employee_id"])
    if _SCHEDULES not in tables:
        op.create_table(
            _SCHEDULES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_run_id", sa.Integer(), nullable=False),
            sa.Column("send_on", sa.Date(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False),
            sa.Column("scheduled_by", sa.String(length=100), nullable=True),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=True,
            ),
            sa.Column("ran_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(
                ["pay_run_id"], ["pay_runs.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("pay_run_id"),
        )
        op.create_index("ix_pay_stub_email_schedules_id", _SCHEDULES, ["id"])


def downgrade() -> None:
    tables = _tables()
    for table in (_SCHEDULES, _EMAILS):
        if table in tables:
            op.drop_table(table)
    present = _columns("employees")
    for column in ("stub_password_enc", "stub_password_mode"):
        if column in present:
            with op.batch_alter_table("employees") as batch:
                batch.drop_column(column)
