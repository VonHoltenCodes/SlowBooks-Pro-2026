"""lien_notices: the Sub a second-tier notice stands behind, and joint check (#1569)

A preliminary notice from a supplier or sub-subcontractor of one of the
contractor's Subs may ask to be paid by joint check. lien_notices gets
subcontractor_id (a foreign key to vendors that clears itself when the
vendor row goes) and joint_check (false on every notice already in the
books). While a notice keeps the mark, the Sub's open bills on the job take
it as a paperwork fact for Hold bills for missing paperwork. Nothing here
works out a date.

Idempotent (a database built by create_all already has the columns). Batch
mode adds the foreign key on SQLite and PostgreSQL alike; downgrade drops
what is there.

Revision ID: c2331c3d9e03
Revises: c2331b2a7c02
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "c2331c3d9e03"
down_revision: Union[str, None] = "c2331b2a7c02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "lien_notices"
FK = "fk_lien_notices_subcontractor_id"


def _have(insp) -> set:
    return {c["name"] for c in insp.get_columns(TABLE)}


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    have = _have(insp)
    if {"subcontractor_id", "joint_check"} <= have:
        return
    with op.batch_alter_table(TABLE) as batch:
        if "subcontractor_id" not in have:
            batch.add_column(sa.Column("subcontractor_id", sa.Integer(), nullable=True))
            batch.create_foreign_key(
                FK, "vendors", ["subcontractor_id"], ["id"], ondelete="SET NULL"
            )
        if "joint_check" not in have:
            batch.add_column(
                sa.Column(
                    "joint_check",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )


def downgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if TABLE not in insp.get_table_names():
        return
    have = _have(insp)
    if not {"subcontractor_id", "joint_check"} & have:
        return
    fks = {f["name"] for f in insp.get_foreign_keys(TABLE)}
    with op.batch_alter_table(TABLE) as batch:
        if FK in fks:
            batch.drop_constraint(FK, type_="foreignkey")
        for col in ("subcontractor_id", "joint_check"):
            if col in have:
                batch.drop_column(col)
