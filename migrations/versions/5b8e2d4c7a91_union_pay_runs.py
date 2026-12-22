"""union payroll, piece 2: a time entry's classification, a fund's benefit
code, and what a pay stub was paid and charged from a sheet (#1654)

- time_entries.union_classification_id — the classification the hours were
  worked in (NULL = the employee's own); time_entries.union_second_wage —
  paid at the wage row's second wage (shift or off-hours work), false for
  every entry that exists today.
- union_funds.benefit_code_id — the managed benefit code a fund posts
  through; made when a pay run or a fund save first needs it.
- pay_stub_union_wages — the hours a stub paid at one wage: local, sheet,
  classification (names kept as they were), second wage, wage, regular,
  overtime and double-time hours, amount.
- pay_stub_union_funds — a fund charged on a stub for one classification
  on one home sheet: hours worked and reported, base, rate, flat part,
  employee and employer amounts, the month a flat monthly fund charged.

Additive: nothing that exists today changes, and a pay run that is not a
union one is figured as before. Each table and column is made only when
missing (books built by create_all upgrade as a no-op). Downgrade drops
them.

Revision ID: 5b8e2d4c7a91
Revises: ef0e37ee346e
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "5b8e2d4c7a91"
down_revision: Union[str, None] = "ef0e37ee346e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("pay_stub_union_wages", "pay_stub_union_funds")
TE_FK = "fk_time_entries_union_classification_id"
TE_IX = "ix_time_entries_union_classification_id"
FUND_FK = "fk_union_funds_benefit_code_id"


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _index(table: str, column: str) -> None:
    op.create_index(f"ix_{table}_{column}", table, [column])


def _named():
    return [
        sa.Column("local_name", sa.String(length=120), nullable=False),
        sa.Column("sheet_label", sa.String(length=120), nullable=False),
        sa.Column("classification_name", sa.String(length=120), nullable=False),
    ]


def upgrade() -> None:
    existing = _tables()
    if "time_entries" in existing:
        have = _columns("time_entries")
        if "union_classification_id" not in have or "union_second_wage" not in have:
            with op.batch_alter_table("time_entries") as batch:
                if "union_classification_id" not in have:
                    batch.add_column(
                        sa.Column(
                            "union_classification_id", sa.Integer(), nullable=True
                        )
                    )
                    batch.create_foreign_key(
                        TE_FK,
                        "union_classifications",
                        ["union_classification_id"],
                        ["id"],
                    )
                    batch.create_index(TE_IX, ["union_classification_id"])
                if "union_second_wage" not in have:
                    batch.add_column(
                        sa.Column(
                            "union_second_wage",
                            sa.Boolean(),
                            nullable=False,
                            server_default=sa.false(),
                        )
                    )
    if "union_funds" in existing and "benefit_code_id" not in _columns("union_funds"):
        with op.batch_alter_table("union_funds") as batch:
            batch.add_column(sa.Column("benefit_code_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                FUND_FK, "benefit_codes", ["benefit_code_id"], ["id"]
            )
    if "pay_stub_union_wages" not in existing:
        op.create_table(
            "pay_stub_union_wages",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=True),
            sa.Column("sheet_id", sa.Integer(), nullable=True),
            sa.Column("classification_id", sa.Integer(), nullable=True),
            *_named(),
            sa.Column("second_wage", sa.Boolean(), nullable=False),
            sa.Column("wage", sa.Numeric(12, 4), nullable=False),
            sa.Column("hours_regular", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_overtime", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_doubletime", sa.Numeric(10, 2), nullable=False),
            sa.Column("amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["local_id"], ["union_locals.id"]),
            sa.ForeignKeyConstraint(["sheet_id"], ["union_rate_sheets.id"]),
            sa.ForeignKeyConstraint(
                ["classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        _index("pay_stub_union_wages", "id")
        _index("pay_stub_union_wages", "pay_stub_id")
    if "pay_stub_union_funds" not in existing:
        op.create_table(
            "pay_stub_union_funds",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("pay_stub_id", sa.Integer(), nullable=False),
            sa.Column("fund_id", sa.Integer(), nullable=True),
            sa.Column("fund_name", sa.String(length=120), nullable=False),
            sa.Column("benefit_code_id", sa.Integer(), nullable=True),
            sa.Column("local_id", sa.Integer(), nullable=True),
            sa.Column("sheet_id", sa.Integer(), nullable=True),
            sa.Column("classification_id", sa.Integer(), nullable=True),
            *_named(),
            sa.Column("paid_by", sa.String(length=24), nullable=False),
            sa.Column("basis", sa.String(length=24), nullable=False),
            sa.Column("hours_worked", sa.Numeric(10, 2), nullable=False),
            sa.Column("hours_reported", sa.Numeric(10, 2), nullable=False),
            sa.Column("base", sa.Numeric(15, 2), nullable=False),
            sa.Column("rate", sa.Numeric(12, 4), nullable=False),
            sa.Column("flat_amount", sa.Numeric(12, 4), nullable=True),
            sa.Column("employee_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("employer_amount", sa.Numeric(15, 2), nullable=False),
            sa.Column("charge_month", sa.String(length=7), nullable=True),
            sa.Column("sort_order", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(
                ["pay_stub_id"], ["pay_stubs.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["fund_id"], ["union_funds.id"]),
            sa.ForeignKeyConstraint(["benefit_code_id"], ["benefit_codes.id"]),
            sa.ForeignKeyConstraint(["local_id"], ["union_locals.id"]),
            sa.ForeignKeyConstraint(["sheet_id"], ["union_rate_sheets.id"]),
            sa.ForeignKeyConstraint(
                ["classification_id"], ["union_classifications.id"]
            ),
            sa.PrimaryKeyConstraint("id"),
        )
        _index("pay_stub_union_funds", "id")
        _index("pay_stub_union_funds", "pay_stub_id")
        _index("pay_stub_union_funds", "fund_id")
        _index("pay_stub_union_funds", "charge_month")


def downgrade() -> None:
    existing = _tables()
    for table in reversed(TABLES):
        if table in existing:
            op.drop_table(table)
    insp = sa.inspect(op.get_bind())
    if "union_funds" in existing and "benefit_code_id" in _columns("union_funds"):
        fks = {f["name"] for f in insp.get_foreign_keys("union_funds")}
        with op.batch_alter_table("union_funds") as batch:
            if FUND_FK in fks:
                batch.drop_constraint(FUND_FK, type_="foreignkey")
            batch.drop_column("benefit_code_id")
    if "time_entries" in existing:
        have = _columns("time_entries")
        if "union_classification_id" in have or "union_second_wage" in have:
            fks = {f["name"] for f in insp.get_foreign_keys("time_entries")}
            indexes = {i["name"] for i in insp.get_indexes("time_entries")}
            with op.batch_alter_table("time_entries") as batch:
                if "union_classification_id" in have:
                    if TE_IX in indexes:
                        batch.drop_index(TE_IX)
                    if TE_FK in fks:
                        batch.drop_constraint(TE_FK, type_="foreignkey")
                    batch.drop_column("union_classification_id")
                if "union_second_wage" in have:
                    batch.drop_column("union_second_wage")
