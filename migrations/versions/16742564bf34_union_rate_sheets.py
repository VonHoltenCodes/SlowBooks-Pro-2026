"""union payroll, piece 1: locals, classifications, funds and dated rate
sheets; an employee's home local and classification (#1654)

- union_locals — a union local: name, union, local number, trade, notes,
  whether the company belongs to the contractor association, active.
- union_classifications — a local's rows: name, kind, sort order, active.
- union_funds — a local's columns: who pays, what it is charged on, which
  earnings count toward a percent, the fund office (a vendor), expense and
  liability accounts, burden routing, association members only, active.
- union_rate_sheets — a local's sheet in force from a date (and an hour)
  to a date or open: label, counties, notes, and the per-union options as
  JSON (the registry is in code, so a new option needs no migration).
- union_wage_rows, union_fund_rates, union_sheet_extras — a sheet's wages,
  fund rates (cells) and premiums and allowances.
- employees.union_local_id and employees.union_classification_id.

Additive: a company that enters no local sees nothing change. Each table
and column is made only when missing (books built by create_all upgrade as
a no-op). Downgrade drops them.

Revision ID: 16742564bf34
Revises: a1569c3e7d2b
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "16742564bf34"
down_revision: Union[str, None] = "a1569c3e7d2b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = (
    "union_locals",
    "union_classifications",
    "union_funds",
    "union_rate_sheets",
    "union_wage_rows",
    "union_fund_rates",
    "union_sheet_extras",
)
# (column, referred table, foreign key name)
EMPLOYEE_COLUMNS = (
    ("union_local_id", "union_locals", "fk_employees_union_local_id"),
    (
        "union_classification_id",
        "union_classifications",
        "fk_employees_union_classification_id",
    ),
)


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _created_at():
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
    )


def _updated_at():
    return sa.Column(
        "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()
    )


def _index(table: str, column: str) -> None:
    op.create_index(f"ix_{table}_{column}", table, [column], unique=False)


def upgrade() -> None:
    existing = _tables()
    if "union_locals" not in existing:
        op.create_table(
            "union_locals",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("union_name", sa.String(length=200), nullable=True),
            sa.Column("local_number", sa.String(length=40), nullable=True),
            sa.Column("trade", sa.String(length=120), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("association_member", sa.Boolean(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            _created_at(),
            _updated_at(),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("name"),
        )
        _index("union_locals", "id")
    if "union_classifications" not in existing:
        op.create_table(
            "union_classifications",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(
                ["local_id"], ["union_locals.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "local_id", "name", name="uq_union_classification_name"
            ),
        )
        _index("union_classifications", "id")
        _index("union_classifications", "local_id")
    if "union_funds" not in existing:
        op.create_table(
            "union_funds",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("paid_by", sa.String(length=24), nullable=False),
            sa.Column("basis", sa.String(length=24), nullable=False),
            sa.Column("percent_includes_foreman_premium", sa.Boolean(), nullable=False),
            sa.Column("percent_includes_vacation", sa.Boolean(), nullable=False),
            sa.Column("vendor_id", sa.Integer(), nullable=True),
            sa.Column("expense_account_id", sa.Integer(), nullable=True),
            sa.Column("liability_account_id", sa.Integer(), nullable=True),
            sa.Column("burden_routing", sa.String(length=12), nullable=False),
            sa.Column("association_only", sa.Boolean(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(
                ["local_id"], ["union_locals.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
            sa.ForeignKeyConstraint(["expense_account_id"], ["accounts.id"]),
            sa.ForeignKeyConstraint(["liability_account_id"], ["accounts.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("local_id", "name", name="uq_union_fund_name"),
        )
        _index("union_funds", "id")
        _index("union_funds", "local_id")
    if "union_rate_sheets" not in existing:
        op.create_table(
            "union_rate_sheets",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=False),
            sa.Column("label", sa.String(length=120), nullable=False),
            sa.Column("effective_from", sa.Date(), nullable=False),
            sa.Column("effective_from_time", sa.Time(), nullable=True),
            sa.Column("effective_to", sa.Date(), nullable=True),
            sa.Column("counties", sa.Text(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("options_json", sa.Text(), nullable=True),
            _created_at(),
            _updated_at(),
            sa.ForeignKeyConstraint(
                ["local_id"], ["union_locals.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        _index("union_rate_sheets", "id")
        _index("union_rate_sheets", "local_id")
    if "union_wage_rows" not in existing:
        op.create_table(
            "union_wage_rows",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("sheet_id", sa.Integer(), nullable=False),
            sa.Column("classification_id", sa.Integer(), nullable=False),
            sa.Column("method", sa.String(length=16), nullable=False),
            sa.Column("value", sa.Numeric(12, 4), nullable=False),
            sa.Column("base_classification_id", sa.Integer(), nullable=True),
            sa.Column("second_wage", sa.Numeric(12, 4), nullable=True),
            sa.Column("advance_after_hours", sa.Numeric(10, 2), nullable=True),
            sa.Column("advance_to_classification_id", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(
                ["sheet_id"], ["union_rate_sheets.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(
                ["classification_id"], ["union_classifications.id"]
            ),
            sa.ForeignKeyConstraint(
                ["base_classification_id"], ["union_classifications.id"]
            ),
            sa.ForeignKeyConstraint(
                ["advance_to_classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "sheet_id", "classification_id", name="uq_union_wage_row"
            ),
        )
        _index("union_wage_rows", "id")
        _index("union_wage_rows", "sheet_id")
    if "union_fund_rates" not in existing:
        op.create_table(
            "union_fund_rates",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("sheet_id", sa.Integer(), nullable=False),
            sa.Column("fund_id", sa.Integer(), nullable=False),
            sa.Column("classification_id", sa.Integer(), nullable=True),
            sa.Column("rate", sa.Numeric(12, 4), nullable=False),
            sa.Column("flat_amount", sa.Numeric(12, 4), nullable=True),
            sa.Column("at_overtime_multiplier", sa.Boolean(), nullable=False),
            sa.ForeignKeyConstraint(
                ["sheet_id"], ["union_rate_sheets.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["fund_id"], ["union_funds.id"]),
            sa.ForeignKeyConstraint(
                ["classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        _index("union_fund_rates", "id")
        _index("union_fund_rates", "sheet_id")
        _index("union_fund_rates", "fund_id")
    if "union_sheet_extras" not in existing:
        op.create_table(
            "union_sheet_extras",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("sheet_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("kind", sa.String(length=20), nullable=False),
            sa.Column("amount", sa.Numeric(12, 4), nullable=False),
            sa.Column("taxable", sa.Boolean(), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["sheet_id"], ["union_rate_sheets.id"], ondelete="CASCADE"
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        _index("union_sheet_extras", "id")
        _index("union_sheet_extras", "sheet_id")

    if "employees" in existing:
        insp = sa.inspect(op.get_bind())
        have = {c["name"] for c in insp.get_columns("employees")}
        missing = [c for c in EMPLOYEE_COLUMNS if c[0] not in have]
        if missing:
            with op.batch_alter_table("employees") as batch:
                for column, referred, fk in missing:
                    batch.add_column(sa.Column(column, sa.Integer(), nullable=True))
                    batch.create_foreign_key(fk, referred, [column], ["id"])
                    batch.create_index(f"ix_employees_{column}", [column])


def downgrade() -> None:
    existing = _tables()
    if "employees" in existing:
        insp = sa.inspect(op.get_bind())
        have = {c["name"] for c in insp.get_columns("employees")}
        present = [c for c in EMPLOYEE_COLUMNS if c[0] in have]
        if present:
            fks = {f["name"] for f in insp.get_foreign_keys("employees")}
            indexes = {i["name"] for i in insp.get_indexes("employees")}
            with op.batch_alter_table("employees") as batch:
                for column, _referred, fk in present:
                    if f"ix_employees_{column}" in indexes:
                        batch.drop_index(f"ix_employees_{column}")
                    if fk in fks:
                        batch.drop_constraint(fk, type_="foreignkey")
                    batch.drop_column(column)
    # Dropping a table drops its indexes with it; children first.
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
