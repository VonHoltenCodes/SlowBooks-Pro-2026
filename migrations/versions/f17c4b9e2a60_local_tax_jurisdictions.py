"""local tax jurisdictions: earned income tax and Local Services Tax (#1691)

- local_tax_jurisdictions — a municipality (or school district, county) the
  company withholds for: name, state, code, collectors, liability account.
- local_tax_rates — its rates from a date.
- pay_stub_local_taxes — what a pay stub was charged, frozen with the stub,
  and the vendor bill that pays it.
- employees.resident_tax_jurisdiction_id, work_tax_jurisdiction_id,
  lst_exempt, lst_exempt_reason — where the employee lives and works.

Additive: every employee that exists today keeps no jurisdictions, so the
flat local tax rate goes on as it was, and no stub is changed. Each table
and column is made only when missing (books built by create_all upgrade as a
no-op). Downgrade drops them.

Revision ID: f17c4b9e2a60
Revises: c41d7e9a1690
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f17c4b9e2a60"
down_revision: Union[str, None] = "c41d7e9a1690"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JURISDICTIONS = "local_tax_jurisdictions"
RATES = "local_tax_rates"
STUB_TAXES = "pay_stub_local_taxes"
EMPLOYEE_KEYS = ("resident_tax_jurisdiction_id", "work_tax_jurisdiction_id")


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _index(table: str, *columns: str) -> None:
    for column in columns:
        op.create_index(f"ix_{table}_{column}", table, [column])


def _keep_the_number_index() -> None:
    """SQLite rebuilds the employees table to add or drop a column with a
    foreign key, and the rebuild leaves out the index on lower(employee_number)
    (reflection can't read an index on an expression): put it back, so two
    employees still can't share a number."""
    if "employee_number" in _columns("employees"):
        op.create_index(
            "uq_employees_employee_number_lower",
            "employees",
            [sa.text("lower(employee_number)")],
            unique=True,
            if_not_exists=True,
        )


def upgrade() -> None:
    existing = _tables()
    if JURISDICTIONS not in existing:
        op.create_table(
            JURISDICTIONS,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("state", sa.String(length=2), nullable=False),
            sa.Column("code", sa.String(length=20), nullable=True),
            sa.Column("collector_vendor_id", sa.Integer(), nullable=True),
            sa.Column("lst_collector_vendor_id", sa.Integer(), nullable=True),
            sa.Column("liability_account_id", sa.Integer(), nullable=True),
            sa.Column("w2_locality", sa.String(length=20), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column(
                "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.Column(
                "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
            ),
            sa.ForeignKeyConstraint(["collector_vendor_id"], ["vendors.id"]),
            sa.ForeignKeyConstraint(["lst_collector_vendor_id"], ["vendors.id"]),
            sa.ForeignKeyConstraint(["liability_account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name", name="uq_local_tax_jurisdiction_name"),
            sa.UniqueConstraint("state", "code", name="uq_local_tax_jurisdiction_code"),
        )
        _index(
            JURISDICTIONS,
            "id",
            "state",
            "collector_vendor_id",
            "lst_collector_vendor_id",
        )
    if RATES not in existing:
        op.create_table(
            RATES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("jurisdiction_id", sa.Integer(), nullable=False),
            sa.Column("effective_date", sa.Date(), nullable=False),
            sa.Column("resident_rate", sa.Numeric(7, 4), nullable=False),
            sa.Column("nonresident_rate", sa.Numeric(7, 4), nullable=False),
            sa.Column("lst_annual", sa.Numeric(15, 2), nullable=False),
            sa.Column("lst_exempt_under", sa.Numeric(15, 2), nullable=True),
            sa.ForeignKeyConstraint(
                ["jurisdiction_id"], [f"{JURISDICTIONS}.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "jurisdiction_id", "effective_date", name="uq_local_tax_rate_date"
            ),
        )
        _index(RATES, "id", "jurisdiction_id")
    if STUB_TAXES not in existing:
        op.create_table(
            STUB_TAXES,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("kind", sa.String(length=3), nullable=False),
            sa.Column("jurisdiction_id", sa.Integer(), nullable=False),
            sa.Column("jurisdiction_name", sa.String(length=120), nullable=False),
            sa.Column("state", sa.String(length=2), nullable=False),
            sa.Column("work_jurisdiction_id", sa.Integer(), nullable=True),
            sa.Column("work_name", sa.String(length=120), nullable=True),
            sa.Column("work_code", sa.String(length=20), nullable=True),
            sa.Column("resident_jurisdiction_id", sa.Integer(), nullable=True),
            sa.Column("resident_name", sa.String(length=120), nullable=True),
            sa.Column("resident_code", sa.String(length=20), nullable=True),
            sa.Column("wages", sa.Numeric(15, 2), nullable=False),
            sa.Column("rate", sa.Numeric(7, 4), nullable=False),
            sa.Column("rate_basis", sa.String(length=12), nullable=True),
            sa.Column("resident_rate", sa.Numeric(7, 4), nullable=True),
            sa.Column("nonresident_rate", sa.Numeric(7, 4), nullable=True),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("annual_amount", sa.Numeric(15, 2), nullable=True),
            sa.Column("waived_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("catch_up_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("liability_account_id", sa.Integer(), nullable=True),
            sa.Column("bill_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["jurisdiction_id"], [f"{JURISDICTIONS}.id"]),
            sa.ForeignKeyConstraint(["work_jurisdiction_id"], [f"{JURISDICTIONS}.id"]),
            sa.ForeignKeyConstraint(
                ["resident_jurisdiction_id"], [f"{JURISDICTIONS}.id"]
            ),
            sa.ForeignKeyConstraint(["liability_account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["bill_id"], ["bills.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "pay_stub_id", "kind", name="uq_pay_stub_local_tax_kind"
            ),
        )
        _index(STUB_TAXES, "id", "pay_stub_id", "jurisdiction_id", "bill_id")
    if "employees" not in existing:
        return
    have = _columns("employees")
    with op.batch_alter_table("employees") as batch:
        for column in EMPLOYEE_KEYS:
            if column in have:
                continue
            batch.add_column(sa.Column(column, sa.Integer(), nullable=True))
            batch.create_foreign_key(
                f"fk_employees_{column}", JURISDICTIONS, [column], ["id"]
            )
            batch.create_index(f"ix_employees_{column}", [column])
        if "lst_exempt" not in have:
            batch.add_column(
                sa.Column(
                    "lst_exempt",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )
        if "lst_exempt_reason" not in have:
            batch.add_column(
                sa.Column("lst_exempt_reason", sa.String(length=20), nullable=True)
            )
    _keep_the_number_index()


def downgrade() -> None:
    existing = _tables()
    if "employees" in existing:
        have = _columns("employees")
        insp = sa.inspect(op.get_bind())
        fks = {f["name"] for f in insp.get_foreign_keys("employees")}
        indexes = {i["name"] for i in insp.get_indexes("employees")}
        with op.batch_alter_table("employees") as batch:
            for column in EMPLOYEE_KEYS:
                if f"ix_employees_{column}" in indexes:
                    batch.drop_index(f"ix_employees_{column}")
                if f"fk_employees_{column}" in fks:
                    batch.drop_constraint(f"fk_employees_{column}", type_="foreignkey")
            for column in (*EMPLOYEE_KEYS, "lst_exempt", "lst_exempt_reason"):
                if column in have:
                    batch.drop_column(column)
        _keep_the_number_index()
    for table in (STUB_TAXES, RATES, JURISDICTIONS):
        if table in existing:
            op.drop_table(table)
