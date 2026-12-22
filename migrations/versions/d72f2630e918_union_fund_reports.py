"""union payroll, piece 3: fund reports (#1654)

- pay_stub_union_funds.employee_amount_figured — the member's amount the
  sheet figured, kept when the pay run withheld less (not enough net pay);
  NULL for every line that exists today (each was withheld in full or
  figured before the shortfall was kept).
- pay_stub_union_wages.fund_classification_id — the home local's
  classification the funds were charged at for the wage line's hours; NULL
  for a line that exists today (the report then takes the line's own
  classification for home work and the employee's home classification for
  work in another local's area).
- employees.union_member_number — the member's number with the union.
- pay_stub_benefits.remittance_bill_id — the vendor bill that remitted the
  line (Benefits → Remittance or a union fund report), so neither bills a
  line twice; NULL for every line that exists today.
- settings benefit_billing_tracked_from — written once, and only in a file
  that already has stub benefit lines: the day billing began to be tracked,
  the highest pay_stub_benefits id then, and the pay runs then still drafts.
  A remittance bill made before today marks nothing and can't be matched
  to its lines exactly (its lines name a code and a date range, all of it
  editable; ranges could overlap; a bill entered by hand names nothing), so
  the remittance screen shows that pay as it always did, says billing was
  not tracked for it, and never calls it "not yet billed"
  (benefits_engine.billing_tracked).
- union_fund_office_accounts — the company's account number with a fund
  office, one per local and fund office.

Additive: nothing that exists today changes (the setting is a new row). Each table and column is made
only when missing (books built by create_all upgrade as a no-op).
Downgrade drops them.

Revision ID: d72f2630e918
Revises: 5b8e2d4c7a91
Create Date: 2026-12-20
"""

from typing import Sequence, Union

from alembic import op
import json
from datetime import date

import sqlalchemy as sa

revision: str = "d72f2630e918"
down_revision: Union[str, None] = "5b8e2d4c7a91"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "union_fund_office_accounts"
WAGE_FK = "fk_pay_stub_union_wages_fund_classification_id"
BILL_FK = "fk_pay_stub_benefits_remittance_bill_id"
BILL_IX = "ix_pay_stub_benefits_remittance_bill_id"
# app/services/benefits_engine.BILLING_TRACKED_KEY (copied: a migration
# never imports app code)
TRACKED_KEY = "benefit_billing_tracked_from"


def _tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _columns(table: str) -> set:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    existing = _tables()
    if "pay_stub_union_funds" in existing and "employee_amount_figured" not in (
        _columns("pay_stub_union_funds")
    ):
        with op.batch_alter_table("pay_stub_union_funds") as batch:
            batch.add_column(
                sa.Column("employee_amount_figured", sa.Numeric(15, 2), nullable=True)
            )
    if "pay_stub_union_wages" in existing and "fund_classification_id" not in (
        _columns("pay_stub_union_wages")
    ):
        with op.batch_alter_table("pay_stub_union_wages") as batch:
            batch.add_column(
                sa.Column("fund_classification_id", sa.Integer(), nullable=True)
            )
            batch.create_foreign_key(
                WAGE_FK,
                "union_classifications",
                ["fund_classification_id"],
                ["id"],
            )
    if "employees" in existing and "union_member_number" not in _columns("employees"):
        with op.batch_alter_table("employees") as batch:
            batch.add_column(
                sa.Column("union_member_number", sa.String(length=40), nullable=True)
            )
    if "pay_stub_benefits" in existing and "remittance_bill_id" not in _columns(
        "pay_stub_benefits"
    ):
        with op.batch_alter_table("pay_stub_benefits") as batch:
            batch.add_column(
                sa.Column("remittance_bill_id", sa.Integer(), nullable=True)
            )
            batch.create_foreign_key(
                BILL_FK, "bills", ["remittance_bill_id"], ["id"], ondelete="SET NULL"
            )
            batch.create_index(BILL_IX, ["remittance_bill_id"])
    _stamp_billing_tracked(existing)
    if TABLE not in existing:
        op.create_table(
            TABLE,
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("local_id", sa.Integer(), nullable=False),
            sa.Column("vendor_id", sa.Integer(), nullable=False),
            sa.Column("account_number", sa.String(length=60), nullable=True),
            sa.ForeignKeyConstraint(
                ["local_id"], ["union_locals.id"], ondelete="CASCADE"
            ),
            sa.ForeignKeyConstraint(["vendor_id"], ["vendors.id"]),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "local_id", "vendor_id", name="uq_union_fund_office_account"
            ),
        )
        op.create_index(f"ix_{TABLE}_id", TABLE, ["id"])
        op.create_index(f"ix_{TABLE}_local_id", TABLE, ["local_id"])


def _stamp_billing_tracked(existing: set) -> None:
    """Record, once, where billing began to be tracked: only in a file with
    stub benefit lines (a new or payless company tracks everything)."""
    if not {"settings", "pay_stub_benefits", "pay_stubs", "pay_runs"} <= existing:
        return
    bind = op.get_bind()
    if bind.execute(
        sa.text("SELECT 1 FROM settings WHERE key = :k"), {"k": TRACKED_KEY}
    ).first():
        return
    through = bind.execute(sa.text("SELECT MAX(id) FROM pay_stub_benefits")).scalar()
    if not through:
        return
    # the runs still drafts: their lines are billed after today, tracked
    drafts = sorted(
        int(rid)
        for rid, status in bind.execute(
            sa.text(
                "SELECT DISTINCT r.id, r.status FROM pay_runs r "
                "JOIN pay_stubs s ON s.pay_run_id = r.id "
                "JOIN pay_stub_benefits b ON b.pay_stub_id = s.id"
            )
        )
        if str(status).split(".")[-1].lower() == "draft"
    )
    value = json.dumps(
        {
            "since": date.today().isoformat(),
            "through_line": int(through),
            "draft_runs": drafts,
        }
    )
    bind.execute(
        sa.text("INSERT INTO settings (key, value) VALUES (:k, :v)"),
        {"k": TRACKED_KEY, "v": value},
    )


def downgrade() -> None:
    existing = _tables()
    if "settings" in existing:
        op.get_bind().execute(
            sa.text("DELETE FROM settings WHERE key = :k"), {"k": TRACKED_KEY}
        )
    if TABLE in existing:
        op.drop_table(TABLE)
    insp = sa.inspect(op.get_bind())
    if "pay_stub_benefits" in existing and "remittance_bill_id" in _columns(
        "pay_stub_benefits"
    ):
        fks = {f["name"] for f in insp.get_foreign_keys("pay_stub_benefits")}
        indexes = {i["name"] for i in insp.get_indexes("pay_stub_benefits")}
        with op.batch_alter_table("pay_stub_benefits") as batch:
            if BILL_IX in indexes:
                batch.drop_index(BILL_IX)
            if BILL_FK in fks:
                batch.drop_constraint(BILL_FK, type_="foreignkey")
            batch.drop_column("remittance_bill_id")
    if "employees" in existing and "union_member_number" in _columns("employees"):
        with op.batch_alter_table("employees") as batch:
            batch.drop_column("union_member_number")
    if "pay_stub_union_wages" in existing and "fund_classification_id" in _columns(
        "pay_stub_union_wages"
    ):
        fks = {f["name"] for f in insp.get_foreign_keys("pay_stub_union_wages")}
        with op.batch_alter_table("pay_stub_union_wages") as batch:
            if WAGE_FK in fks:
                batch.drop_constraint(WAGE_FK, type_="foreignkey")
            batch.drop_column("fund_classification_id")
    if "pay_stub_union_funds" in existing and "employee_amount_figured" in _columns(
        "pay_stub_union_funds"
    ):
        with op.batch_alter_table("pay_stub_union_funds") as batch:
            batch.drop_column("employee_amount_figured")
